using System.Net;
using System.Net.Http.Json;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.AI;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging.Abstractions;
using PackCheck.Api.Ask;
using PackCheck.Api.Gaps;

namespace PackCheck.Api.Tests;

internal sealed class MemoryReports : IGapReportStore
{
    public Dictionary<string, GapReport> Saved { get; } = [];

    public Task<GapReport?> LatestAsync(string document, CancellationToken cancellationToken = default) =>
        Task.FromResult(Saved.GetValueOrDefault(document));

    public Task SaveAsync(GapReport report, CancellationToken cancellationToken = default)
    {
        Saved[report.Document] = report;
        return Task.CompletedTask;
    }
}

internal sealed class TestLifetime : IHostApplicationLifetime
{
    public CancellationToken ApplicationStarted => CancellationToken.None;

    public CancellationToken ApplicationStopping => CancellationToken.None;

    public CancellationToken ApplicationStopped => CancellationToken.None;

    public void StopApplication()
    {
    }
}

public class GapRunnerTests
{
    private static readonly Requirement One = new("QH-001", "Supply a certificate.", null, "Other", null, null, 1);

    private const string Met = """{"applies": "yes", "status": "Met", "reason": "ok", "pack_findings": [], "citations": []}""";

    private static GapService Service(IRequirementStore store, IChatClient chat) => new(store, new FakeSearch(Pack.WorkCover), chat,
        new GapOptions(10, 2, null, "/nowhere", Pack.CheckDate), new NoPackFindings(), NullLogger<GapService>.Instance);

    private static async Task<GapRun> Finished(GapRunner runner, string id)
    {
        for (var i = 0; i < 200; i++)
        {
            var run = runner.Get(id)!;
            if (run.Status != GapRun.Running)
            {
                return run;
            }

            await Task.Delay(20);
        }

        throw new TimeoutException("The run didn't finish.");
    }

    [Fact]
    public async Task ARunCountsProgressAndSavesTheReport()
    {
        using var chat = new SequenceChat(Met);
        var reports = new MemoryReports();
        var runner = new GapRunner(Service(new FakeStore(One, One with { Id = "QH-002" }), chat), reports, new TestLifetime(),
            NullLogger<GapRunner>.Instance);

        var started = runner.Start("qh");
        var run = await Finished(runner, started.Id);

        Assert.Equal((GapRun.Finished, 2, 2), (run.Status, run.Done, run.Total));
        Assert.NotNull(run.FinishedAt);
        var saved = reports.Saved["qh"];
        Assert.Equal(2, saved.Items.Count);
        Assert.NotNull(saved.CheckedAt);
    }

    [Fact]
    public void ASecondStartForTheSameDocumentJoinsTheRunningOne()
    {
        using var chat = new SequenceChat(Met);
        var runner = new GapRunner(Service(new FakeStore(One), chat), new MemoryReports(), new TestLifetime(), NullLogger<GapRunner>.Instance);

        var first = runner.Start("qh");
        var second = runner.Start("qh");

        Assert.Equal(first.Id, second.Id);
    }

    [Fact]
    public async Task AFailedRunSaysWhy()
    {
        using var chat = new SequenceChat(Met);
        var runner = new GapRunner(Service(new FakeStore(One), chat), new MemoryReports(), new TestLifetime(), NullLogger<GapRunner>.Instance);

        var run = await Finished(runner, runner.Start("not-extracted").Id);

        Assert.Equal(GapRun.Failed, run.Status);
        Assert.Contains("not-extracted", run.Error, StringComparison.Ordinal);
    }
}

public sealed class FileGapReportStoreTests : IDisposable
{
    private readonly DirectoryInfo _dir = Directory.CreateTempSubdirectory("packcheck-gaps-");

    public void Dispose() => _dir.Delete(recursive: true);

    [Fact]
    public async Task SavesAndReadsTheLatestReport()
    {
        var store = new FileGapReportStore(_dir.FullName);
        var summary = new GapSummary(1, new Dictionary<string, int> { ["Met"] = 1 }, new Dictionary<string, int>(), 0, 0, 0, 0, 0, 0);
        var report = new GapReport("qh", "Prequal", "A principal", "grok-4.7", 4, null, Pack.CheckDate, summary, [], [],
            DateTimeOffset.Parse("2027-02-01T00:00:00Z", System.Globalization.CultureInfo.InvariantCulture));

        await store.SaveAsync(report);
        var read = await store.LatestAsync("qh");

        Assert.Equal(("qh", 1, report.CheckedAt), (read!.Document, read.Summary.ByStatus["Met"], read.CheckedAt));
        Assert.Null(await store.LatestAsync("other"));
    }

    [Fact]
    public async Task AReportSavedBeforeTheAuditHasNoPackFindings()
    {
        await File.WriteAllTextAsync(Path.Combine(_dir.FullName, "old.json"), """
            {"document": "old", "title": "T", "publisher": "P", "checkDate": "2027-02-01",
             "summary": {"requirements": 0, "byStatus": {}, "byApplies": {}}, "items": []}
            """);

        var read = await new FileGapReportStore(_dir.FullName).LatestAsync("old");

        Assert.Empty(read!.PackFindings);
        Assert.Null(read.CheckedAt);
    }
}

public class GapRunEndpointTests(WebApplicationFactory<Program> factory) : IClassFixture<WebApplicationFactory<Program>>
{
    private const string Met = """{"applies": "yes", "status": "Met", "reason": "ok", "pack_findings": [], "citations": []}""";

    private HttpClient Client(MemoryReports reports) => factory.WithWebHostBuilder(b => b.WithSignInOff().ConfigureTestServices(services =>
    {
        services.AddSingleton(new GapOptions(10, 2, null, "/nowhere", Pack.CheckDate));
        services.AddSingleton<IRequirementStore>(new FakeStore(new Requirement("QH-001", "Supply a certificate.", null, "Other", null, null, 1)));
        services.AddSingleton<IPackFindingStore>(new NoPackFindings());
        services.AddSingleton<IGapReportStore>(reports);
        services.AddSingleton<IPackSearch>(new FakeSearch(Pack.WorkCover));
        services.AddSingleton<IChatClient>(new SequenceChat(Met));
    })).CreateClient();

    [Fact]
    public async Task ARunStartsInTheBackgroundAndItsReportBecomesTheLatest()
    {
        var reports = new MemoryReports();
        using var client = Client(reports);

        using var none = await client.GetAsync(new Uri("/gaps/reports/qh", UriKind.Relative));
        Assert.Equal(HttpStatusCode.NotFound, none.StatusCode);

        using var start = await client.PostAsJsonAsync("/gaps/runs", new { document = "qh" });
        Assert.Equal(HttpStatusCode.Accepted, start.StatusCode);
        var run = await start.Content.ReadFromJsonAsync<GapRun>();
        for (var i = 0; i < 200 && run!.Status == GapRun.Running; i++)
        {
            await Task.Delay(20);
            run = await client.GetFromJsonAsync<GapRun>($"/gaps/runs/{run.Id}");
        }

        Assert.Equal((GapRun.Finished, 1, 1), (run!.Status, run.Done, run.Total));
        var latest = await client.GetFromJsonAsync<GapReport>("/gaps/reports/qh");
        Assert.Equal("Met", Assert.Single(latest!.Items).Status);
        var principals = await client.GetFromJsonAsync<Principal[]>("/principals");
        var qh = Assert.Single(principals!);
        Assert.Equal(("qh", 1, 1), (qh.Id, qh.Requirements, qh.LastSummary!.Requirements));
    }

    [Fact]
    public async Task UnknownDocumentsAndRunsAreNotFound()
    {
        using var client = Client(new MemoryReports());
        using var start = await client.PostAsJsonAsync("/gaps/runs", new { document = "minres-everything" });
        Assert.Equal(HttpStatusCode.NotFound, start.StatusCode);
        using var run = await client.GetAsync(new Uri("/gaps/runs/nope", UriKind.Relative));
        Assert.Equal(HttpStatusCode.NotFound, run.StatusCode);
        using var bad = await client.GetAsync(new Uri("/gaps/reports/..%2Fsecrets", UriKind.Relative));
        Assert.Equal(HttpStatusCode.NotFound, bad.StatusCode);
    }
}
