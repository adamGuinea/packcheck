using System.Net;
using System.Text;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.DependencyInjection;
using PackCheck.Api.Ask;
using PackCheck.Api.Gaps;
using PdfSharp.Pdf.IO;

namespace PackCheck.Api.Tests;

public class GapExportTests
{
    internal static GapReport Report(int extra = 0)
    {
        static Citation Cite(string file, int? page, string? sheet = null) =>
            new(file, null, null, null, false, page, sheet, null, "quote", true);

        var items = new List<GapItem>
        {
            new("QH-009", "Have a written health and safety policy.", "HSE policy and leadership", null, 3, "Met", "yes",
                "HSE Policy signed.pdf states the policy.", [Cite("HSE Policy signed.pdf", 1)], [], [], GapUsage.None, null),
            new("QH-001", "Supply public liability, and/or \"PI\" certificates.", "Insurance – public liability", null, 1, "Expired", "yes",
                "=HYPERLINK(\"x\") expired, 18/01/2027.", [Cite("COC Public Liability 26-27.pdf", 1), Cite("COC Public Liability 26-27.pdf", 1)],
                ["P-001"], [], GapUsage.None, null),
            new("QH-038", "Have a system for heavy vehicle permits.", "Heavy vehicles and transport", "If the business operates heavy vehicles",
                8, "Missing", "unclear", "No system in the pack.", [Cite("Training Matrix 2026 (current).xlsx", null, "Matrix")], [], [],
                GapUsage.None, null),
        };
        for (var i = 0; i < extra; i++)
        {
            items.Add(items[0] with { Id = $"QH-{100 + i}", Reason = string.Concat(Enumerable.Repeat("A longer reason. ", 12)) });
        }

        PackFinding Finding(string id, string status, string reason, string file) =>
            new(id, "document", "review", "Other", status, reason, file, null, null, null, null, "quote", true);

        var summary = new GapSummary(items.Count,
            items.GroupBy(i => i.Status).ToDictionary(g => g.Key, g => g.Count()), new Dictionary<string, int>(), 0, 2, 1, 0, 0, 0);
        return new GapReport("qh-hs-gui-001", "HS-GUI-0001", "Queensland Hydro", "grok-4.7", 4, "Isaac Valley Hydraulics Pty Ltd",
            Pack.CheckDate, summary, items,
            [
                new(Finding("P-001", "Expired", "Public liability expired on 18/01/2027.", "COC Public Liability 26-27.pdf"), ["QH-001"], false),
                new(Finding("P-013", "Partial", "The emergency procedure was due for review on 14/10/2026.", "Emergency Response.docx"), [], true),
            ],
            DateTimeOffset.Parse("2027-01-31T08:00:00Z", System.Globalization.CultureInfo.InvariantCulture));
    }

    [Theory]
    [InlineData("plain", "plain")]
    [InlineData("a, b", "\"a, b\"")]
    [InlineData("say \"hi\"", "\"say \"\"hi\"\"\"")]
    [InlineData("two\nlines", "\"two\nlines\"")]
    [InlineData("=SUM(A1)", "'=SUM(A1)")]
    [InlineData("+61 7", "'+61 7")]
    [InlineData("-1", "'-1")]
    [InlineData("@cmd", "'@cmd")]
    public void CellsAreQuotedAndNeverAFormula(string value, string expected) => Assert.Equal(expected, GapExport.Cell(value));

    [Fact]
    public void TheCsvHasGapsFirstThenProblemsOutsideTheRequirements()
    {
        var bytes = GapExport.Csv(Report());

        Assert.Equal(Encoding.UTF8.GetPreamble(), bytes[..3]);
        var lines = Encoding.UTF8.GetString(bytes[3..]).Split("\r\n", StringSplitOptions.RemoveEmptyEntries);
        Assert.Equal(string.Join(',', GapExport.CsvHeader), lines[0]);
        Assert.Equal(["QH-038", "QH-001", "QH-009", "P-013"], lines[1..].Select(l => l.Split(',')[1]));
        Assert.StartsWith("Requirement,QH-001,1,Insurance – public liability,\"Supply public liability, and/or \"\"PI\"\" certificates.\"", lines[2],
            StringComparison.Ordinal);
        Assert.Contains("\"'=HYPERLINK(\"\"x\"\") expired, 18/01/2027.\"", lines[2], StringComparison.Ordinal);
        Assert.Contains(",COC Public Liability 26-27.pdf p. 1,P-001: Public liability expired on 18/01/2027.", lines[2], StringComparison.Ordinal);
        Assert.Contains("Training Matrix 2026 (current).xlsx (sheet Matrix)", lines[1], StringComparison.Ordinal);
        Assert.StartsWith("Outside the requirements,P-013,", lines[4], StringComparison.Ordinal);
    }

    [Fact]
    public void ThePdfIsAPdfWithTheFontEmbeddedAndRunsOverPages()
    {
        var bytes = GapExport.Pdf(Report(extra: 40));

        Assert.Equal("%PDF-", Encoding.ASCII.GetString(bytes, 0, 5));
        var text = Encoding.Latin1.GetString(bytes);
        Assert.Contains("+Liberation#20Sans", text, StringComparison.Ordinal); // a subset of the font ("#20" is a space)
        Assert.Equal(2, text.Split("/FontFile2").Length - 1); // regular and bold, embedded
        using var stream = new MemoryStream(bytes);
        using var pdf = PdfReader.Open(stream, PdfDocumentOpenMode.Import);
        Assert.True(pdf.PageCount > 1, $"a long matrix runs over pages ({pdf.PageCount})");
        Assert.Equal("PackCheck gap report: HS-GUI-0001", pdf.Info.Title);
    }

    [Fact]
    public void ThePdfPagesAreLandscape()
    {
        using var stream = new MemoryStream(GapExport.Pdf(Report()));
        using var pdf = PdfReader.Open(stream, PdfDocumentOpenMode.Import);
        Assert.True(pdf.Pages[0].Width.Point > pdf.Pages[0].Height.Point, "A4 landscape");
    }

    [Theory]
    [InlineData("Emergency Response.docx", 1, null, "Document control", ", Document control")]
    [InlineData("plant register.xlsx", 1, "Safety equipment", null, ", sheet Safety equipment")]
    [InlineData("prestarts scanned.pdf", 2, null, "Week ending", ", p. 2")]
    public void PackFindingsArePlacedByPageOnlyForPdfsAndImages(string file, int page, string? sheet, string? section, string expected)
    {
        var f = new PackFinding("P-1", "document", "review", "Other", "Partial", "r", file, null, page, sheet, section, "q", true);
        Assert.Equal(expected, GapExport.Where(f));
    }

    [Fact]
    public void FilesAreNamedForTheDocumentAndCheckDate()
    {
        Assert.Equal("packcheck-gaps-qh-hs-gui-001-2027-02-01.csv", GapExport.FileName(Report(), "csv"));
    }
}

public class GapExportEndpointTests(WebApplicationFactory<Program> factory) : IClassFixture<WebApplicationFactory<Program>>
{
    private HttpClient Client(MemoryReports reports) => factory.WithWebHostBuilder(b => b.WithSignInOff().ConfigureTestServices(services =>
        services.AddSingleton<IGapReportStore>(reports))).CreateClient();

    [Theory]
    [InlineData("csv", "text/csv", "packcheck-gaps-qh-hs-gui-001-2027-02-01.csv")]
    [InlineData("pdf", "application/pdf", "packcheck-gaps-qh-hs-gui-001-2027-02-01.pdf")]
    public async Task ExportsTheLatestSavedReport(string format, string type, string name)
    {
        var reports = new MemoryReports();
        reports.Saved["qh-hs-gui-001"] = GapExportTests.Report();
        using var client = Client(reports);

        using var response = await client.GetAsync(new Uri($"/gaps/reports/qh-hs-gui-001/export.{format}", UriKind.Relative));

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(type, response.Content.Headers.ContentType?.MediaType);
        Assert.Equal(name, response.Content.Headers.ContentDisposition?.FileNameStar);
    }

    [Theory]
    [InlineData("/gaps/reports/qh-hs-gui-001/export.xlsx")]
    [InlineData("/gaps/reports/nothing-saved/export.csv")]
    public async Task UnknownFormatsAndMissingReportsAreNotFound(string url)
    {
        using var client = Client(new MemoryReports());
        using var response = await client.GetAsync(new Uri(url, UriKind.Relative));
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }
}
