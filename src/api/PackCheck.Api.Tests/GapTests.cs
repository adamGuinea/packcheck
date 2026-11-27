using System.Net;
using System.Net.Http.Json;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.AI;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging.Abstractions;
using PackCheck.Api.Ask;
using PackCheck.Api.Gaps;

namespace PackCheck.Api.Tests;

internal sealed class FakeFindings(params PackFinding[] findings) : IPackFindingStore
{
    public Task<IReadOnlyList<PackFinding>> LoadAsync(CancellationToken cancellationToken = default) =>
        Task.FromResult<IReadOnlyList<PackFinding>>(findings);
}

internal sealed class FakeStore(params Requirement[] requirements) : IRequirementStore
{
    public Task<RequirementSet> LoadAsync(string document, CancellationToken cancellationToken = default) =>
        document == "qh"
            ? Task.FromResult(new RequirementSet(new RequirementSource("qh", "Prequalification", "A principal"), "grok-4.7", 4, requirements))
            : throw new UnknownDocumentException($"No extracted requirements for '{document}'.");

    public IReadOnlyList<string> Documents() => ["qh"];
}

/// <summary>Replies per call, in order, and records the most calls in flight at once.</summary>
internal sealed class SequenceChat(params string[] replies) : IChatClient
{
    private int _next = -1;
    private int _inFlight;

    public int MaxInFlight { get; private set; }

    public List<IList<ChatMessage>> Calls { get; } = [];

    public async Task<ChatResponse> GetResponseAsync(IEnumerable<ChatMessage> messages, ChatOptions? options = null,
        CancellationToken cancellationToken = default)
    {
        var now = Interlocked.Increment(ref _inFlight);
        lock (Calls)
        {
            MaxInFlight = Math.Max(MaxInFlight, now);
            Calls.Add(messages.ToList());
        }

        await Task.Delay(20, cancellationToken);
        Interlocked.Decrement(ref _inFlight);
        var reply = replies[Math.Min(Interlocked.Increment(ref _next), replies.Length - 1)];
        return new ChatResponse(new ChatMessage(ChatRole.Assistant, reply))
        {
            Usage = new UsageDetails { InputTokenCount = 1000, OutputTokenCount = 50, TotalTokenCount = 1200 },
            ModelId = "fake",
        };
    }

    public IAsyncEnumerable<ChatResponseUpdate> GetStreamingResponseAsync(IEnumerable<ChatMessage> messages, ChatOptions? options = null,
        CancellationToken cancellationToken = default) => throw new NotSupportedException();

    public object? GetService(Type serviceType, object? serviceKey = null) => null;

    public void Dispose()
    {
    }
}

public class GapServiceTests
{
    private static readonly Requirement Workcover = new("QH-002", "Supply a WorkCover certificate of currency.", "Pre-Qualification",
        "Insurance – workers' compensation", "", ["WorkCover certificate of currency"], 1);

    private static readonly Requirement Policy = new("QH-009", "Have a written health and safety policy.", "Section 2",
        "HSE policy and leadership", null, null, 3);

    private const string MetReply = """
        {"applies": "yes", "status": "Met", "reason": "WorkCover COC.pdf is current to 30 June 2027.",
         "citations": [{"passage": 1, "quote": "1 July 2026 to 30 June 2027"}, {"passage": 7, "quote": "out of range"}]}
        """;

    private static GapOptions Options(int concurrency = 4) =>
        new(GapOptions.DefaultPassages, concurrency, "Isaac Valley Hydraulics Pty Ltd", "/nowhere", Pack.CheckDate);

    private static GapService Service(IChatClient chat, IPackSearch search, params Requirement[] requirements) =>
        new(new FakeStore(requirements), search, chat, Options(), new NoPackFindings(), NullLogger<GapService>.Instance);

    [Fact]
    public async Task AFindingHasItsStatusReasonAndCheckedCitations()
    {
        using var chat = new SequenceChat(MetReply);
        var search = new FakeSearch(Pack.WorkCover);

        var report = await Service(chat, search, Workcover).CheckAsync("qh");

        var item = Assert.Single(report.Items);
        Assert.Equal(("QH-002", "Met", "yes", 1), (item.Id, item.Status, item.Applies, item.PrincipalPage));
        var citation = Assert.Single(item.Citations);
        Assert.Equal(("WorkCover COC.pdf", 1, true), (citation.File, citation.Page, citation.QuoteVerified));
        Assert.Equal(GapOptions.DefaultPassages + GapService.SupersededAllowance, search.Top);
        Assert.Equal(1, report.Summary.ByStatus["Met"]);
        Assert.Equal(("qh", "grok-4.7", 4), (report.Document, report.ExtractionModel, report.ExtractionPromptVersion));
    }

    [Fact]
    public async Task ThePromptCarriesTheSupplierCheckDateConditionAndEvidence()
    {
        using var chat = new SequenceChat(MetReply);

        await Service(chat, new FakeSearch(Pack.WorkCover, Pack.SmpRevA), Workcover).CheckAsync("qh");

        var system = chat.Calls[0][0].Text;
        var user = chat.Calls[0][1].Text;
        Assert.Contains("Isaac Valley Hydraulics Pty Ltd", system, StringComparison.Ordinal);
        Assert.Contains("1 February 2027", system, StringComparison.Ordinal);
        Assert.Contains("Requirement QH-002 from Prequalification (A principal)", user, StringComparison.Ordinal);
        Assert.Contains("Condition: none", user, StringComparison.Ordinal);
        Assert.Contains("Evidence the principal expects: WorkCover certificate of currency", user, StringComparison.Ordinal);
        Assert.DoesNotContain("SUPERSEDED", user, StringComparison.Ordinal);
        Assert.DoesNotContain("Safety Management Plan 2024.docx", user, StringComparison.Ordinal);
    }

    [Fact]
    public async Task SupersededPassagesAreLeftOutButTheModelStillReadsTheFullNumber()
    {
        using var chat = new SequenceChat(MetReply);
        var current = Enumerable.Range(0, 20).Select(i => Pack.WorkCover with { Id = $"c-{i}" });
        var search = new FakeSearch([Pack.SmpRevA, .. current]);

        var item = Assert.Single((await Service(chat, search, Workcover).CheckAsync("qh")).Items);

        Assert.Equal(GapOptions.DefaultPassages + GapService.SupersededAllowance, search.Top);
        Assert.Equal(GapOptions.DefaultPassages, item.Retrieved.Count);
        Assert.DoesNotContain(item.Retrieved, p => p.Superseded);
    }

    [Fact]
    public void EachKindOfEvidenceGetsASearchAndResultsAreInterleaved()
    {
        var two = Workcover with { Evidence = ["WorkCover certificate of currency", "Policy schedule"] };
        Assert.Equal(["Supply a WorkCover certificate of currency. WorkCover certificate of currency; Policy schedule",
            "WorkCover certificate of currency", "Policy schedule"], GapPrompt.Queries(two));
        Assert.Equal(["Have a written health and safety policy."], GapPrompt.Queries(Policy));

        var a = new[] { Pack.WorkCover, Pack.Matrix };
        var b = new[] { Pack.SmpRevA, Pack.WorkCover };
        Assert.Equal(["a-000", "b-000", "c-000"], GapService.Interleave([a, b]).Select(p => p.Id));
    }

    [Fact]
    public void TheSearchQueryIncludesTheExpectedEvidence()
    {
        Assert.Equal("Supply a WorkCover certificate of currency. WorkCover certificate of currency", GapPrompt.Query(Workcover));
        Assert.Equal("Have a written health and safety policy.", GapPrompt.Query(Policy));
    }

    [Fact]
    public async Task AnUnusableReplyIsAnErrorForThatRequirementOnly()
    {
        using var chat = new SequenceChat(MetReply, """{"applies": "yes", "status": "Probably", "reason": "", "citations": []}""");

        var report = await Service(chat, new FakeSearch(Pack.WorkCover), Workcover, Policy).CheckAsync("qh");

        Assert.Equal(2, report.Items.Count);
        Assert.Equal(1, report.Summary.ByStatus["Met"]);
        Assert.Equal(1, report.Summary.ByStatus["Error"]);
        var error = Assert.Single(report.Items, i => i.Status == GapStatus.Error);
        Assert.Contains("ModelReplyException", error.Error, StringComparison.Ordinal);
    }

    [Fact]
    public async Task NoMoreThanTheConcurrencyLimitRunAtOnce()
    {
        using var chat = new SequenceChat(MetReply);
        var requirements = Enumerable.Range(1, 9).Select(i => Workcover with { Id = $"QH-{i:000}" }).ToArray();
        var service = new GapService(new FakeStore(requirements), new FakeSearch(Pack.WorkCover), chat, Options(concurrency: 2),
            new NoPackFindings(), NullLogger<GapService>.Instance);

        var report = await service.CheckAsync("qh");

        Assert.Equal(9, report.Items.Count);
        Assert.Equal(requirements.Select(r => r.Id), report.Items.Select(i => i.Id));
        Assert.InRange(chat.MaxInFlight, 1, 2);
    }

    [Fact]
    public async Task KnownPackProblemsAreOfferedAndTheOnesNoRequirementUsesAreOutside()
    {
        var expired = new PackFinding("P-001", "expiry", "expiry", "Insurance – public liability", "Expired",
            "Public liability expired on 18/01/2027.", "COC.pdf", null, 1, null, null, "18/01/2027", true);
        var review = new PackFinding("P-002", "document", "review", "Emergency preparedness", "Partial",
            "The emergency procedure was due for review 14/10/2026.", "Emergency Response.docx", null, null, null, null, "Review", true);
        using var chat = new SequenceChat("""
            {"applies": "yes", "status": "Expired", "reason": "Public liability expired.", "pack_findings": ["P-001", "P-999"],
             "citations": [{"passage": 1, "quote": "1 July 2026 to 30 June 2027"}]}
            """);
        var service = new GapService(new FakeStore(Workcover), new FakeSearch(Pack.WorkCover), chat, Options(),
            new FakeFindings(expired, review), NullLogger<GapService>.Instance);

        var report = await service.CheckAsync("qh");

        Assert.Contains("- P-002 [Emergency preparedness] Emergency Response.docx: The emergency procedure", chat.Calls[0][1].Text,
            StringComparison.Ordinal);
        Assert.Equal(["P-001"], Assert.Single(report.Items).PackFindings);
        Assert.Equal(["QH-002"], report.PackFindings.Single(u => u.Finding.Id == "P-001").RequirementIds);
        Assert.True(report.PackFindings.Single(u => u.Finding.Id == "P-002").OutsideRequirements);
        Assert.Equal((2, 1), (report.Summary.PackFindings, report.Summary.OutsideRequirements));
    }

    [Fact]
    public async Task ChosenIdsAreCheckedAndUnknownOnesRejected()
    {
        using var chat = new SequenceChat(MetReply);
        var service = Service(chat, new FakeSearch(Pack.WorkCover), Workcover, Policy);

        var report = await service.CheckAsync("qh", ["QH-009"]);

        Assert.Equal("QH-009", Assert.Single(report.Items).Id);
        await Assert.ThrowsAsync<UnknownDocumentException>(() => service.CheckAsync("qh", ["QH-999"]));
    }
}

public sealed class FileRequirementStoreTests : IDisposable
{
    private readonly DirectoryInfo _dir = Directory.CreateTempSubdirectory("packcheck-requirements-");

    public void Dispose() => _dir.Delete(recursive: true);

    private FileRequirementStore Store() => new(new GapOptions(10, 4, null, _dir.FullName, Pack.CheckDate));

    [Fact]
    public async Task ReadsTheExtractorsFile()
    {
        // The shape requirements/extract.py writes, with fields the API doesn't use.
        await File.WriteAllTextAsync(Path.Combine(_dir.FullName, "qh-hs-gui-001.json"), """
            {"source": {"id": "qh-hs-gui-001", "title": "Prequalification", "publisher": "Queensland Hydro", "file": "x.pdf"},
             "pages": 13, "model": "grok-4.7", "prompt_version": 4, "summary": {},
             "requirements": [{"id": "QH-001", "text": "Supply certificates.", "section": "Process", "category": "Other",
               "condition": "", "evidence": ["COC"], "quote": "Supply", "page": 1, "quote_verified": true}]}
            """);

        var set = await Store().LoadAsync("qh-hs-gui-001");

        Assert.Equal(("Queensland Hydro", 4), (set.Source.Publisher, set.PromptVersion));
        var r = Assert.Single(set.Requirements);
        Assert.Equal(("QH-001", 1, "COC"), (r.Id, r.Page, r.Evidence![0]));
    }

    [Theory]
    [InlineData("../secrets")]
    [InlineData("QH")]
    [InlineData("not-extracted")]
    public async Task OnlyExtractedDocumentIdsLoad(string document)
    {
        await Assert.ThrowsAsync<UnknownDocumentException>(() => Store().LoadAsync(document));
    }
}

public class GapEndpointTests(WebApplicationFactory<Program> factory) : IClassFixture<WebApplicationFactory<Program>>
{
    private HttpClient Client() => factory.WithWebHostBuilder(b => b.WithSignInOff().ConfigureTestServices(services =>
    {
        services.AddSingleton(new GapOptions(10, 4, null, "/nowhere", Pack.CheckDate));
        services.AddSingleton<IRequirementStore>(new FakeStore());
        services.AddSingleton<IPackFindingStore>(new NoPackFindings());
        services.AddSingleton<IPackSearch>(new FakeSearch(Pack.WorkCover));
        services.AddSingleton<IChatClient>(new SequenceChat("{}"));
    })).CreateClient();

    [Fact]
    public async Task ANamelessDocumentIsABadRequest()
    {
        using var client = Client();
        using var response = await client.PostAsJsonAsync("/gaps", new { document = " " });
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task AnUnknownDocumentIsNotFound()
    {
        using var client = Client();
        using var response = await client.PostAsJsonAsync("/gaps", new { document = "minres-everything" });
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task AnEmptyDocumentGivesAnEmptyReport()
    {
        using var client = Client();
        using var response = await client.PostAsJsonAsync("/gaps", new { document = "qh" });
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var report = await response.Content.ReadFromJsonAsync<GapReport>();
        Assert.Equal(0, report!.Summary.Requirements);
    }
}
