using System.Text.Json.Serialization;
using PackCheck.Api.Ask;

namespace PackCheck.Api.Gaps;

/// <summary>Check the pack against a principal document's extracted requirements; optionally only some of them.</summary>
public sealed record GapRequest(string? Document, IReadOnlyList<string>? Ids);

/// <summary>One requirement as `uv run python -m requirements` wrote it (requirements/README.md).</summary>
public sealed record Requirement(
    string Id,
    string Text,
    string? Section,
    string Category,
    string? Condition,
    IReadOnlyList<string>? Evidence,
    int Page);

public sealed record RequirementSource(string Id, string Title, string Publisher);

/// <summary>A principal document's requirements file: data/cache/requirements/&lt;id&gt;.json.</summary>
public sealed record RequirementSet(
    RequirementSource Source,
    string? Model,
    [property: JsonPropertyName("prompt_version")] int? PromptVersion,
    IReadOnlyList<Requirement> Requirements);

/// <summary>The four findings the gap matrix shows, plus Error when a requirement couldn't be checked.</summary>
public static class GapStatus
{
    public const string Met = "Met";
    public const string Partial = "Partial";
    public const string Missing = "Missing";
    public const string Expired = "Expired";
    public const string Error = "Error";

    public static readonly string[] Findings = [Met, Partial, Missing, Expired];
}

/// <summary>Whether a requirement applies to this supplier: "yes", "no" or "unclear" (GAP-3).</summary>
public static class Applies
{
    public const string Yes = "yes";
    public const string No = "no";
    public const string Unclear = "unclear";

    public static readonly string[] All = [Yes, No, Unclear];
}

/// <summary>The finding for one requirement, with the pack passages it rests on.</summary>
public sealed record GapItem(
    string Id,
    string Requirement,
    string Category,
    string? Condition,
    int PrincipalPage,
    string Status,
    string Applies,
    string Reason,
    IReadOnlyList<Citation> Citations,
    IReadOnlyList<string> PackFindings,
    IReadOnlyList<RetrievedPassage> Retrieved,
    GapUsage Usage,
    string? Error);

public sealed record GapUsage(string? Model, long InputTokens, long OutputTokens, long ReasoningTokens, long SearchMs, long ModelMs)
{
    public static readonly GapUsage None = new(null, 0, 0, 0, 0, 0);
}

public sealed record GapSummary(
    int Requirements,
    IReadOnlyDictionary<string, int> ByStatus,
    IReadOnlyDictionary<string, int> ByApplies,
    int UnverifiedQuotes,
    int PackFindings,
    int OutsideRequirements,
    long InputTokens,
    long OutputTokens,
    long ElapsedMs);

/// <summary>The gap matrix for one principal document: a finding per requirement.</summary>
public sealed record GapReport(
    string Document,
    string Title,
    string Publisher,
    string? ExtractionModel,
    int? ExtractionPromptVersion,
    string? Supplier,
    DateOnly CheckDate,
    GapSummary Summary,
    IReadOnlyList<GapItem> Items,
    IReadOnlyList<PackFindingUse> PackFindings,
    DateTimeOffset? CheckedAt = null);

/// <summary>
/// Gap check settings. Passages: how many search results the model reads per requirement (GAP-2). Concurrency: how
/// many requirements are checked at once (the model's rate limit is the ceiling). Supplier: the legal name the
/// evidence should be in. RequirementsDirectory: where the extracted requirements are (REQ-4: not committed).
/// </summary>
public sealed record GapOptions(int Passages, int Concurrency, string? Supplier, string RequirementsDirectory, DateOnly CheckDate)
{
    public const int DefaultPassages = 10;
    public const int DefaultConcurrency = 4;

    public static GapOptions FromConfiguration(IConfiguration configuration, string contentRoot)
    {
        ArgumentNullException.ThrowIfNull(configuration);
        var dir = configuration["PACKCHECK_REQUIREMENTS_DIR"];
        if (string.IsNullOrWhiteSpace(dir))
        {
            // The repo's data/cache/requirements, found from the API's folder the same way as the .env.
            var root = DotEnv.Find(contentRoot)?.DirectoryName ?? contentRoot;
            dir = Path.Combine(root, "data", "cache", "requirements");
        }

        var concurrency = int.TryParse(configuration["PACKCHECK_GAP_CONCURRENCY"], out var c) && c > 0 ? c : DefaultConcurrency;
        var supplier = configuration["PACKCHECK_SUPPLIER"];
        return new GapOptions(DefaultPassages, concurrency, string.IsNullOrWhiteSpace(supplier) ? null : supplier.Trim(), dir,
            AskOptions.FromConfiguration(configuration).CheckDate);
    }
}
