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
}

public sealed partial class FileRequirementStore(GapOptions options) : IRequirementStore
{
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
public sealed partial class GapService(IRequirementStore store, IPackSearch search, IChatClient chat, GapOptions options, ILogger<GapService> logger)
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    /// <summary>Extra results asked of search, so dropping superseded passages still leaves enough.</summary>
    public const int SupersededAllowance = 5;

    public async Task<GapReport> CheckAsync(string document, IReadOnlyCollection<string>? ids = null,
        CancellationToken cancellationToken = default)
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
        var items = new GapItem[requirements.Count];
        await Parallel.ForEachAsync(
            Enumerable.Range(0, requirements.Count),
            new ParallelOptions { MaxDegreeOfParallelism = options.Concurrency, CancellationToken = cancellationToken },
            async (i, ct) => items[i] = await CheckOneSafelyAsync(requirements[i], principal, ct).ConfigureAwait(false)).ConfigureAwait(false);

        var summary = new GapSummary(
            items.Length,
            Count(items.Select(x => x.Status), [.. GapStatus.Findings, GapStatus.Error]),
            Count(items.Select(x => x.Applies), Applies.All),
            items.Sum(x => x.Citations.Count(c => !c.QuoteVerified)),
            items.Sum(x => x.Usage.InputTokens),
            items.Sum(x => x.Usage.OutputTokens),
            (long)Stopwatch.GetElapsedTime(started).TotalMilliseconds);
        return new GapReport(document, set.Source.Title, set.Source.Publisher, set.Model, set.PromptVersion, options.Supplier,
            options.CheckDate, summary, items);
    }

    private async Task<GapItem> CheckOneSafelyAsync(Requirement requirement, string principal, CancellationToken cancellationToken)
    {
        try
        {
            return await CheckOneAsync(requirement, principal, cancellationToken).ConfigureAwait(false);
        }
        catch (Exception e) when (e is not OperationCanceledException)
        {
            LogFailed(logger, requirement.Id, e);
            return new GapItem(requirement.Id, requirement.Text, requirement.Category, requirement.Condition, requirement.Page,
                GapStatus.Error, Applies.Unclear, "This requirement couldn't be checked.", [], [], GapUsage.None,
                $"{e.GetType().Name}: {e.Message.Split('\n')[0]}");
        }
    }

    public async Task<GapItem> CheckOneAsync(Requirement requirement, string principal, CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(requirement);
        var started = Stopwatch.GetTimestamp();
        // Superseded revisions are never evidence that a requirement is met (GAP-7), so leave them out, keeping
        // the number of passages the model reads the same.
        var found = await search.SearchAsync(GapPrompt.Query(requirement), options.Passages + SupersededAllowance, cancellationToken)
            .ConfigureAwait(false);
        var passages = found.Where(p => !p.Superseded).Take(options.Passages).ToList();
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
                new ChatMessage(ChatRole.User, GapPrompt.User(requirement, principal, passages)),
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
            reply.Status, reply.Applies, reply.Reason.Trim(), citations, retrieved,
            new GapUsage(response.ModelId, usage.InputTokens, usage.OutputTokens, usage.ReasoningTokens, searchMs, modelMs), null);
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

    private sealed record Reply(string Applies, string Status, string Reason, IReadOnlyList<ReplyCitation> Citations);

    private sealed record ReplyCitation(int Passage, string Quote);
}
