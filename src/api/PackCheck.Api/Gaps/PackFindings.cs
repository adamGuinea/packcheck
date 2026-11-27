using System.Text.Json;

namespace PackCheck.Api.Gaps;

/// <summary>
/// A problem found in the pack itself, whatever a principal asks (#40): from the document audit, a missing referenced
/// document, a SWMS that contradicts a procedure, or an expired item in the expiry register. Written by
/// `uv run python -m audit` to data/cache/audit/findings.json (audit/README.md).
/// </summary>
public sealed record PackFinding(
    string Id,
    string Source,
    string Check,
    string Category,
    string Status,
    string Reason,
    string File,
    string? DocumentNumber,
    int? Page,
    string? Sheet,
    string? Section,
    string Quote,
    bool QuoteVerified);

/// <summary>A pack finding in the gap report, with the requirements whose findings took it into account (GAP-9).</summary>
public sealed record PackFindingUse(PackFinding Finding, IReadOnlyList<string> RequirementIds, bool OutsideRequirements);

public interface IPackFindingStore
{
    /// <summary>The findings, or an empty list when the audit hasn't been built (the gap check still runs).</summary>
    Task<IReadOnlyList<PackFinding>> LoadAsync(CancellationToken cancellationToken = default);
}

public sealed class FilePackFindingStore(string path) : IPackFindingStore
{
    private static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };

    public string Path { get; } = path;

    public static FilePackFindingStore FromConfiguration(IConfiguration configuration, string contentRoot)
    {
        ArgumentNullException.ThrowIfNull(configuration);
        var path = configuration["PACKCHECK_AUDIT_FINDINGS"];
        if (string.IsNullOrWhiteSpace(path))
        {
            var root = DotEnv.Find(contentRoot)?.DirectoryName ?? contentRoot;
            path = System.IO.Path.Combine(root, "data", "cache", "audit", "findings.json");
        }

        return new FilePackFindingStore(path);
    }

    public async Task<IReadOnlyList<PackFinding>> LoadAsync(CancellationToken cancellationToken = default)
    {
        if (!File.Exists(Path))
        {
            return [];
        }

        var stream = File.OpenRead(Path);
        await using (stream.ConfigureAwait(false))
        {
            var file = await JsonSerializer.DeserializeAsync<FindingsFile>(stream, Json, cancellationToken).ConfigureAwait(false);
            return file?.Findings ?? [];
        }
    }

    private sealed record FindingsFile(IReadOnlyList<PackFinding> Findings);
}

public sealed class NoPackFindings : IPackFindingStore
{
    public Task<IReadOnlyList<PackFinding>> LoadAsync(CancellationToken cancellationToken = default) =>
        Task.FromResult<IReadOnlyList<PackFinding>>([]);
}
