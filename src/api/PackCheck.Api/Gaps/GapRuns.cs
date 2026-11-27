using System.Collections.Concurrent;
using System.Text.Json;

namespace PackCheck.Api.Gaps;

/// <summary>A principal document whose requirements have been extracted, with its latest saved check if any.</summary>
public sealed record Principal(string Id, string Title, string Publisher, int Requirements, string? ExtractionModel,
    DateTimeOffset? LastCheckedAt, GapSummary? LastSummary);

/// <summary>A gap check running in the background (GAP-11): how far it's got, and how it ended.</summary>
public sealed record GapRun(string Id, string Document, string Status, int Done, int Total, DateTimeOffset StartedAt,
    DateTimeOffset? FinishedAt, string? Error)
{
    public const string Running = "running";
    public const string Finished = "finished";
    public const string Failed = "failed";
}

/// <summary>The latest finished check for each principal document, kept on disk so the screen opens on it (GAP-12).</summary>
public interface IGapReportStore
{
    Task<GapReport?> LatestAsync(string document, CancellationToken cancellationToken = default);

    Task SaveAsync(GapReport report, CancellationToken cancellationToken = default);
}

public sealed class FileGapReportStore(string directory) : IGapReportStore
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web) { WriteIndented = true };

    public static FileGapReportStore FromConfiguration(IConfiguration configuration, string contentRoot)
    {
        ArgumentNullException.ThrowIfNull(configuration);
        var dir = configuration["PACKCHECK_GAP_REPORTS_DIR"];
        if (string.IsNullOrWhiteSpace(dir))
        {
            var root = DotEnv.Find(contentRoot)?.DirectoryName ?? contentRoot;
            dir = Path.Combine(root, "data", "cache", "gaps");
        }

        return new FileGapReportStore(dir);
    }

    private string PathFor(string document) => Path.Combine(directory, document + ".json");

    public async Task<GapReport?> LatestAsync(string document, CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(document);
        var path = PathFor(document);
        if (!File.Exists(path))
        {
            return null;
        }

        var stream = File.OpenRead(path);
        await using (stream.ConfigureAwait(false))
        {
            var report = await JsonSerializer.DeserializeAsync<GapReport>(stream, Json, cancellationToken).ConfigureAwait(false);
            // Reports saved before the audit (GAP-9) have no pack findings.
            return report is null ? null : report with { PackFindings = report.PackFindings ?? [] };
        }
    }

    public async Task SaveAsync(GapReport report, CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(report);
        Directory.CreateDirectory(directory);
        var path = PathFor(report.Document);
        var temp = path + ".tmp";
        var stream = File.Create(temp);
        await using (stream.ConfigureAwait(false))
        {
            await JsonSerializer.SerializeAsync(stream, report, Json, cancellationToken).ConfigureAwait(false);
        }

        File.Move(temp, path, overwrite: true); // never a half-written latest report
    }
}

/// <summary>
/// Runs gap checks in the background (GAP-11): one at a time per document, progress counted per requirement, the
/// report saved as that document's latest when it finishes. Runs live in memory, so a restart forgets them; the saved
/// reports stay.
/// </summary>
public sealed partial class GapRunner(GapService gaps, IGapReportStore reports, IHostApplicationLifetime lifetime,
    ILogger<GapRunner> logger)
{
    private readonly ConcurrentDictionary<string, GapRun> _runs = new(StringComparer.Ordinal);

    public GapRun? Get(string id) => _runs.TryGetValue(id, out var run) ? run : null;

    /// <summary>Starts a check, or returns the one already running for this document.</summary>
    public GapRun Start(string document)
    {
        lock (_runs)
        {
            var running = _runs.Values.FirstOrDefault(r => r.Document == document && r.Status == GapRun.Running);
            if (running is not null)
            {
                return running;
            }

            var run = new GapRun(Guid.NewGuid().ToString("n"), document, GapRun.Running, 0, 0, DateTimeOffset.UtcNow, null, null);
            _runs[run.Id] = run;
            _ = Task.Run(() => RunAsync(run.Id, document), lifetime.ApplicationStopping);
            return run;
        }
    }

    private async Task RunAsync(string id, string document)
    {
        try
        {
            var report = await gaps.CheckAsync(document, null,
                (done, total) => _runs.AddOrUpdate(id, _ => throw new InvalidOperationException(), (_, r) => r with { Done = done, Total = total }),
                lifetime.ApplicationStopping).ConfigureAwait(false);
            await reports.SaveAsync(report, lifetime.ApplicationStopping).ConfigureAwait(false);
            _runs.AddOrUpdate(id, _ => throw new InvalidOperationException(),
                (_, r) => r with { Status = GapRun.Finished, FinishedAt = DateTimeOffset.UtcNow });
        }
        catch (Exception e)
        {
            LogFailed(logger, document, e);
            _runs.AddOrUpdate(id, _ => throw new InvalidOperationException(),
                (_, r) => r with { Status = GapRun.Failed, FinishedAt = DateTimeOffset.UtcNow, Error = e.Message.Split('\n')[0] });
        }
    }

    [LoggerMessage(Level = LogLevel.Error, Message = "Gap check run failed for {Document}")]
    private static partial void LogFailed(ILogger logger, string document, Exception exception);
}
