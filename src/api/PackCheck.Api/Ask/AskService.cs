using System.Diagnostics;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Extensions.AI;
using PackCheck.Api.Models;

namespace PackCheck.Api.Ask;

/// <summary>Thrown when the model's reply can't be used: not JSON, or not the shape asked for.</summary>
public sealed class ModelReplyException(string message, Exception? inner = null) : Exception(message, inner);

/// <summary>
/// Answers a question from the pack (#14): hybrid search for the passages, then the chat model with a strict
/// JSON schema, answering only from them. Citations are mapped back to file, page and section, and every
/// quote is checked against its passage.
/// </summary>
public sealed partial class AskService(IPackSearch search, IChatClient chat, AskOptions options)
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    public async Task<AskResponse> AskAsync(string question, CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(question);
        question = question.Trim();

        var started = Stopwatch.GetTimestamp();
        var passages = await search.SearchAsync(question, options.Passages, cancellationToken).ConfigureAwait(false);
        var searchMs = (long)Stopwatch.GetElapsedTime(started).TotalMilliseconds;
        var retrieved = passages
            .Select((p, i) => new RetrievedPassage(i + 1, p.File, PageFor(p), p.Sheet, p.Section, p.Superseded, p.Score))
            .ToList();

        if (passages.Count == 0)
        {
            return new AskResponse(question, false, AskPrompt.NotFound, [], retrieved, new AskUsage(null, 0, 0, 0, searchMs, 0), options.CheckDate);
        }

        var chatOptions = new ChatOptions
        {
            ResponseFormat = ChatResponseFormat.ForJsonSchema(AskPrompt.Schema, "answer"),
            // Ask the OpenAI-compatible API for strict schema adherence, not just a hint.
            AdditionalProperties = new AdditionalPropertiesDictionary { ["strict"] = true },
        };
        started = Stopwatch.GetTimestamp();
        var response = await chat.GetResponseAsync(
            [
                new ChatMessage(ChatRole.System, AskPrompt.System(options.CheckDate)),
                new ChatMessage(ChatRole.User, AskPrompt.User(question, passages)),
            ],
            chatOptions,
            cancellationToken).ConfigureAwait(false);
        var modelMs = (long)Stopwatch.GetElapsedTime(started).TotalMilliseconds;

        var reply = Parse(response.Text);
        var usage = ModelUsage.From(response.Usage);
        var askUsage = new AskUsage(response.ModelId, usage.InputTokens, usage.OutputTokens, usage.ReasoningTokens, searchMs, modelMs);
        if (!reply.Found)
        {
            return new AskResponse(question, false, AskPrompt.NotFound, [], retrieved, askUsage, options.CheckDate);
        }

        var citations = reply.Citations
            .Where(c => c.Passage >= 1 && c.Passage <= passages.Count && !string.IsNullOrWhiteSpace(c.Quote))
            .DistinctBy(c => (c.Passage, c.Quote))
            .Select(c => ToCitation(passages[c.Passage - 1], c.Quote))
            .ToList();
        return new AskResponse(question, true, reply.Answer.Trim(), citations, retrieved, askUsage, options.CheckDate);
    }

    /// <summary>The page to cite: PDFs and images have real pages; a Word file is cited by section instead.</summary>
    public static int? PageFor(Passage p)
    {
        ArgumentNullException.ThrowIfNull(p);
        var ext = Path.GetExtension(p.File).ToUpperInvariant();
        return ext is ".DOCX" or ".XLSX" ? null : p.Page;
    }

    public static Citation ToCitation(Passage p, string quote)
    {
        ArgumentNullException.ThrowIfNull(p);
        ArgumentNullException.ThrowIfNull(quote);
        quote = quote.Trim();
        return new Citation(p.File, p.DocumentNumber, p.Title, p.Revision, p.Superseded, PageFor(p), p.Sheet, p.Section, quote,
            QuoteVerified: Flat(p.Content).Contains(Flat(quote), StringComparison.Ordinal));
    }

    /// <summary>Compare text the way eval/retrieval.py does: ignore whitespace, case and dash style.</summary>
    public static string Flat(string s)
    {
        ArgumentNullException.ThrowIfNull(s);
        var dashes = Dashes().Replace(s, "-");
        return Whitespace().Replace(dashes, "").ToUpperInvariant();
    }

    private static Reply Parse(string text)
    {
        try
        {
            return JsonSerializer.Deserialize<Reply>(text, Json)
                ?? throw new ModelReplyException("The model returned an empty reply.");
        }
        catch (JsonException e)
        {
            throw new ModelReplyException($"The model's reply wasn't the JSON asked for: {text[..Math.Min(text.Length, 200)]}", e);
        }
    }

    [GeneratedRegex(@"[‐-―−]")]
    private static partial Regex Dashes();

    [GeneratedRegex(@"\s+")]
    private static partial Regex Whitespace();

    private sealed record Reply(bool Found, string Answer, IReadOnlyList<ReplyCitation> Citations);

    private sealed record ReplyCitation(int Passage, string Quote);
}
