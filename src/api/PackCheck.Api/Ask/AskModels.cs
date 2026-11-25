namespace PackCheck.Api.Ask;

public sealed record AskRequest(string? Question);

/// <summary>The answer to a question about the pack, with a citation for every passage it relies on.</summary>
public sealed record AskResponse(
    string Question,
    bool Found,
    string Answer,
    IReadOnlyList<Citation> Citations,
    IReadOnlyList<RetrievedPassage> Retrieved,
    AskUsage Usage,
    DateOnly CheckDate);

/// <summary>
/// Where the answer came from. <c>Page</c> is set for PDFs and images; Word files are one "page" to
/// Document Intelligence, so they're cited by <c>Section</c>, and Excel by <c>Sheet</c>.
/// <c>QuoteVerified</c> is false when the quote isn't found word for word in the passage.
/// </summary>
public sealed record Citation(
    string File,
    string? DocumentNumber,
    string? Title,
    string? Revision,
    bool Superseded,
    int? Page,
    string? Sheet,
    string? Section,
    string Quote,
    bool QuoteVerified);

/// <summary>What search returned, best first: for checking retrieval (#36) and debugging.</summary>
public sealed record RetrievedPassage(int Number, string File, int? Page, string? Sheet, string? Section, bool Superseded, double Score);

public sealed record AskUsage(string? Model, long InputTokens, long OutputTokens, long ReasoningTokens, long SearchMs, long ModelMs);

/// <summary>/ask settings: how many passages the model reads, and the "as of" date for expiries.</summary>
public sealed record AskOptions(int Passages, DateOnly CheckDate)
{
    /// <summary>8, not 5: recall@8 0.94 against 0.90 at 5, for about 1,500 input tokens (ASK-2).</summary>
    public const int DefaultPassages = 8;

    public static AskOptions FromConfiguration(IConfiguration configuration)
    {
        ArgumentNullException.ThrowIfNull(configuration);
        var date = DateOnly.TryParse(configuration["PACKCHECK_CHECK_DATE"], System.Globalization.CultureInfo.InvariantCulture, out var d)
            ? d
            : DateOnly.FromDateTime(DateTime.UtcNow);
        return new AskOptions(DefaultPassages, date);
    }
}
