using System.Diagnostics;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Extensions.AI;
using PackCheck.Api.Ask;
using PackCheck.Api.Models;

namespace PackCheck.Api.Gaps;

/// <summary>Thrown when a principal document's requirements haven't been extracted (or the id isn't one).</summary>
public sealed class UnknownDocumentException(string message) : Exception(message);

/// <summary>Reads the extracted requirements written by `uv run python -m requirements` (REQ-1, REQ-4).</summary>
public interface IRequirementStore
{
    Task<RequirementSet> LoadAsync(string document, CancellationToken cancellationToken = default);

    /// <summary>The ids of the principal documents whose requirements have been extracted.</summary>
    IReadOnlyList<string> Documents();
}

public sealed partial class FileRequirementStore(GapOptions options) : IRequirementStore
{
    /// <summary>The ids of the principal documents whose requirements have been extracted.</summary>
    public IReadOnlyList<string> Documents() =>
        Directory.Exists(options.RequirementsDirectory)
            ? Directory.EnumerateFiles(options.RequirementsDirectory, "*.json")
                .Select(Path.GetFileNameWithoutExtension)
                .OfType<string>()
                .Where(n => DocumentId().IsMatch(n))
                .Order(StringComparer.Ordinal)
                .ToList()
            : [];

    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    public async Task<RequirementSet> LoadAsync(string document, CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(document);
        if (!DocumentId().IsMatch(document))
        {
            throw new UnknownDocumentException($"'{document}' isn't a document id (letters, digits and hyphens).");
        }

        var path = Path.Combine(options.RequirementsDirectory, document + ".json");
        if (!File.Exists(path))
        {
            throw new UnknownDocumentException(
                $"No extracted requirements for '{document}'. Run: uv run python -m requirements {document}");
        }

        var stream = File.OpenRead(path);
        await using (stream.ConfigureAwait(false))
        {
            return await JsonSerializer.DeserializeAsync<RequirementSet>(stream, Json, cancellationToken).ConfigureAwait(false)
                ?? throw new UnknownDocumentException($"{path} is empty.");
        }
    }

    [GeneratedRegex("^[a-z0-9][a-z0-9-]{0,63}$")]
    private static partial Regex DocumentId();
}

/// <summary>
/// The gap checker (#18): for each requirement, search the pack for evidence, then ask the chat model for a finding
/// (Met / Partial / Missing / Expired, whether it applies, a one-line reason and citations) against a strict schema.
/// Requirements are checked in parallel, up to <see cref="GapOptions.Concurrency"/> at a time. A requirement that
/// fails (a bad reply, a rate limit) comes back as Error instead of failing the whole run.
/// </summary>
public sealed partial class GapService(IRequirementStore store, IPackSearch search, IChatClient chat, GapOptions options,
    IPackFindingStore packFindings, ILogger<GapService> logger)
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    /// <summary>Extra results asked of search, so dropping superseded passages still leaves enough.</summary>
    public const int SupersededAllowance = 5;

    public async Task<GapReport> CheckAsync(string document, IReadOnlyCollection<string>? ids = null,
        Action<int, int>? onProgress = null, CancellationToken cancellationToken = default)
    {
        var started = Stopwatch.GetTimestamp();
        var set = await store.LoadAsync(document, cancellationToken).ConfigureAwait(false);
        var requirements = ids is { Count: > 0 }
            ? set.Requirements.Where(r => ids.Contains(r.Id)).ToList()
            : set.Requirements.ToList();
        if (ids is { Count: > 0 } && requirements.Count != ids.Count)
        {
            var unknown = ids.Except(set.Requirements.Select(r => r.Id));
            throw new UnknownDocumentException($"Unknown requirement ids for {document}: {string.Join(", ", unknown)}");
        }

        var principal = $"{set.Source.Title} ({set.Source.Publisher})";
        var known = await packFindings.LoadAsync(cancellationToken).ConfigureAwait(false);
        var items = new GapItem[requirements.Count];
        var done = 0;
        onProgress?.Invoke(0, requirements.Count);
        await Parallel.ForEachAsync(
            Enumerable.Range(0, requirements.Count),
            new ParallelOptions { MaxDegreeOfParallelism = options.Concurrency, CancellationToken = cancellationToken },
            async (i, ct) =>
            {
                items[i] = await CheckOneSafelyAsync(requirements[i], principal, known, ct).ConfigureAwait(false);
                onProgress?.Invoke(Interlocked.Increment(ref done), requirements.Count);
            }).ConfigureAwait(false);

        // Each pack finding with the requirements that took it into account; the rest are outside the principal's
        // requirements (GAP-9).
        var uses = known
            .Select(f =>
            {
                var ids = items.Where(x => x.PackFindings.Contains(f.Id)).Select(x => x.Id).ToList();
                return new PackFindingUse(f, ids, ids.Count == 0);
            })
            .ToList();
        var summary = new GapSummary(
            items.Length,
            Count(items.Select(x => x.Status), [.. GapStatus.Findings, GapStatus.Error]),
            Count(items.Select(x => x.Applies), Applies.All),
            items.Sum(x => x.Citations.Count(c => !c.QuoteVerified)),
            uses.Count,
            uses.Count(u => u.OutsideRequirements),
            items.Sum(x => x.Usage.InputTokens),
            items.Sum(x => x.Usage.OutputTokens),
            (long)Stopwatch.GetElapsedTime(started).TotalMilliseconds);
        return new GapReport(document, set.Source.Title, set.Source.Publisher, set.Model, set.PromptVersion, options.Supplier,
            options.CheckDate, summary, items, uses, DateTimeOffset.UtcNow);
    }

    private async Task<GapItem> CheckOneSafelyAsync(Requirement requirement, string principal, IReadOnlyList<PackFinding> known,
        CancellationToken cancellationToken)
    {
        try
        {
            return await CheckOneAsync(requirement, principal, known, cancellationToken).ConfigureAwait(false);
        }
        catch (Exception e) when (e is not OperationCanceledException)
        {
            LogFailed(logger, requirement.Id, e);
            return new GapItem(requirement.Id, requirement.Text, requirement.Category, requirement.Condition, requirement.Page,
                GapStatus.Error, Applies.Unclear, "This requirement couldn't be checked.", [], [], [], GapUsage.None,
                $"{e.GetType().Name}: {e.Message.Split('\n')[0]}");
        }
    }

    public async Task<GapItem> CheckOneAsync(Requirement requirement, string principal, IReadOnlyList<PackFinding>? known = null,
        CancellationToken cancellationToken = default)
    {
        known ??= [];
        ArgumentNullException.ThrowIfNull(requirement);
        var started = Stopwatch.GetTimestamp();
        // One search for the requirement, and one for each kind of evidence it expects (GAP-10), merged in turn so
        // each search's best passages come first. Superseded revisions are never evidence that a requirement is met
        // (GAP-7), so they're left out, keeping the number of passages the model reads the same.
        var results = new List<IReadOnlyList<Passage>>();
        foreach (var query in GapPrompt.Queries(requirement))
        {
            results.Add(await search.SearchAsync(query, options.Passages + SupersededAllowance, cancellationToken).ConfigureAwait(false));
        }

        var passages = Interleave(results).Where(p => !p.Superseded).Take(options.Passages).ToList();
        var searchMs = (long)Stopwatch.GetElapsedTime(started).TotalMilliseconds;
        var retrieved = passages
            .Select((p, i) => new RetrievedPassage(i + 1, p.File, AskService.PageFor(p), p.Sheet, p.Section, p.Superseded, p.Score))
            .ToList();

        var chatOptions = new ChatOptions
        {
            ResponseFormat = ChatResponseFormat.ForJsonSchema(GapPrompt.Schema, "finding"),
            AdditionalProperties = new AdditionalPropertiesDictionary { ["strict"] = true },
        };
        started = Stopwatch.GetTimestamp();
        var response = await chat.GetResponseAsync(
            [
                new ChatMessage(ChatRole.System, GapPrompt.System(options.CheckDate, options.Supplier)),
                new ChatMessage(ChatRole.User, GapPrompt.User(requirement, principal, passages, known)),
            ],
            chatOptions,
            cancellationToken).ConfigureAwait(false);
        var modelMs = (long)Stopwatch.GetElapsedTime(started).TotalMilliseconds;

        var reply = Parse(response.Text);
        var usage = ModelUsage.From(response.Usage);
        var citations = reply.Citations
            .Where(c => c.Passage >= 1 && c.Passage <= passages.Count && !string.IsNullOrWhiteSpace(c.Quote))
            .DistinctBy(c => (c.Passage, c.Quote))
            .Select(c => AskService.ToCitation(passages[c.Passage - 1], c.Quote))
            .ToList();
        return new GapItem(requirement.Id, requirement.Text, requirement.Category, requirement.Condition, requirement.Page,
            reply.Status, reply.Applies, reply.Reason.Trim(), citations,
            (reply.PackFindings ?? []).Where(id => known.Any(f => f.Id == id)).Distinct().ToList(), retrieved,
            new GapUsage(response.ModelId, usage.InputTokens, usage.OutputTokens, usage.ReasoningTokens, searchMs, modelMs), null);
    }

    /// <summary>The first result of each search, then the second of each, and so on, without repeats.</summary>
    public static IEnumerable<Passage> Interleave(IReadOnlyList<IReadOnlyList<Passage>> results)
    {
        ArgumentNullException.ThrowIfNull(results);
        var seen = new HashSet<string>(StringComparer.Ordinal);
        for (var rank = 0; results.Any(r => rank < r.Count); rank++)
        {
            foreach (var r in results)
            {
                if (rank < r.Count && seen.Add(r[rank].Id))
                {
                    yield return r[rank];
                }
            }
        }
    }

    private static Dictionary<string, int> Count(IEnumerable<string> values, IEnumerable<string> keys)
    {
        var counts = keys.ToDictionary(k => k, _ => 0);
        foreach (var v in values)
        {
            counts[v] = counts.GetValueOrDefault(v) + 1;
        }

        return counts;
    }

    private static Reply Parse(string text)
    {
        Reply? reply;
        try
        {
            reply = JsonSerializer.Deserialize<Reply>(text, Json);
        }
        catch (JsonException e)
        {
            throw new ModelReplyException($"The model's reply wasn't the JSON asked for: {text[..Math.Min(text.Length, 200)]}", e);
        }

        if (reply is null || !GapStatus.Findings.Contains(reply.Status) || !Applies.All.Contains(reply.Applies))
        {
            throw new ModelReplyException($"The model's finding wasn't one of the allowed values: {text[..Math.Min(text.Length, 200)]}");
        }

        return reply;
    }

    [LoggerMessage(Level = LogLevel.Warning, Message = "Gap check failed for {RequirementId}")]
    private static partial void LogFailed(ILogger logger, string requirementId, Exception exception);

    private sealed record Reply(string Applies, string Status, string Reason, IReadOnlyList<ReplyCitation> Citations,
        [property: System.Text.Json.Serialization.JsonPropertyName("pack_findings")] IReadOnlyList<string>? PackFindings);

    private sealed record ReplyCitation(int Passage, string Quote);
}
