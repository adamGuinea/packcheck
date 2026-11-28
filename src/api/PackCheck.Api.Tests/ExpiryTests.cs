using System.Net;
using System.Net.Http.Json;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.DependencyInjection;
using PackCheck.Api.Expiries;

namespace PackCheck.Api.Tests;

internal sealed class FakeExpiryStore(params StoredExpiry[] items) : IExpiryStore
{
    public Task<StoredRegister> LoadAsync(CancellationToken cancellationToken = default) =>
        Task.FromResult(new StoredRegister("2027-02-01", "grok-4.7", "2027-01-31T00:00:00+00:00", items));
}

public class ExpiryServiceTests
{
    internal static StoredExpiry Item(string what, string due, string? replacedBy = null) => new(what, "Josh Albrecht (W03)",
        "training", "expires", due, due, false, null, replacedBy, $"W03 | Josh Albrecht | {due}", "First aid", "Training Matrix.xlsx",
        "IVH-HSE-REG-001", 1, "Matrix", null, [new ExpirySource("Training Matrix.xlsx", 1, "Matrix")]);

    private static ExpiryService Service(params StoredExpiry[] items) =>
        new(new FakeExpiryStore(items), new ExpiryOptions("/nowhere", ExpiryOptions.Days, Pack.CheckDate));

    [Theory]
    [InlineData("2027-01-31", "expired")]
    [InlineData("2027-02-01", "expiring")]
    [InlineData("2027-04-01", "expiring")]
    [InlineData("2027-04-03", "current")]
    public void StatusIsWorkedOutAgainstTheCheckDate(string due, string expected)
    {
        Assert.Equal(expected, ExpiryService.StatusFor(DateOnly.Parse(due, System.Globalization.CultureInfo.InvariantCulture), Pack.CheckDate, 60));
    }

    [Fact]
    public async Task TheRegisterHasStatusesAndASummary()
    {
        var register = await Service(Item("First aid", "2026-11-12"), Item("Heights", "2027-03-01"), Item("Isolation", "2028-04-20"))
            .GetAsync();

        Assert.Equal((Pack.CheckDate, 60), (register.CheckDate, register.ExpiringDays));
        Assert.Equal(["expired", "expiring", "current"], register.Items.Select(i => i.Status));
        Assert.Equal((3, 1, 1, 1, 1), (register.Summary.Items, register.Summary.Expired, register.Summary.Expiring, register.Summary.Current,
            register.Summary.ExpiredNotReplaced));
    }

    [Fact]
    public async Task AShorterWindowAndAStatusFilterNeedNoRebuild()
    {
        var service = Service(Item("First aid", "2026-11-12"), Item("Heights", "2027-03-01"));

        var register = await service.GetAsync(days: 7, status: "current");

        Assert.Equal("Heights", Assert.Single(register.Items).What);
        Assert.Equal(2, register.Summary.Items);
    }

    [Fact]
    public async Task AReplacementOnlyCountsIfItsStillInDate()
    {
        var register = await Service(Item("First aid", "2026-11-12", replacedBy: "2029-11-12"), Item("Heights", "2026-01-01", replacedBy: "2026-06-01"))
            .GetAsync();

        Assert.Equal("2029-11-12", register.Items.Single(i => i.What == "First aid").ReplacedBy);
        Assert.Null(register.Items.Single(i => i.What == "Heights").ReplacedBy);
        Assert.Equal(1, register.Summary.ExpiredNotReplaced);
    }

    [Fact]
    public async Task AnotherCheckDateChangesTheStatusesAndDaysLeft()
    {
        var service = Service(Item("First aid", "2026-11-12", replacedBy: "2027-03-01"), Item("Heights", "2027-03-01"));

        var now = await service.GetAsync();
        var later = await service.GetAsync(checkDate: new DateOnly(2027, 3, 2));

        Assert.Equal([-81, 28], now.Items.Select(i => i.DaysLeft));
        Assert.Equal("2027-03-01", now.Items[0].ReplacedBy);
        Assert.Equal(new DateOnly(2027, 3, 2), later.CheckDate);
        Assert.Equal([-110, -1], later.Items.Select(i => i.DaysLeft));
        Assert.Equal(["expired", "expired"], later.Items.Select(i => i.Status));
        Assert.Null(later.Items[0].ReplacedBy); // the renewal has run out by then too
        Assert.Equal(2, later.Summary.ExpiredNotReplaced);
    }
}

public sealed class FileExpiryStoreTests : IDisposable
{
    private readonly DirectoryInfo _dir = Directory.CreateTempSubdirectory("packcheck-expiries-");

    public void Dispose() => _dir.Delete(recursive: true);

    [Fact]
    public async Task ReadsThePythonRegister()
    {
        var path = Path.Combine(_dir.FullName, "register.json");
        await File.WriteAllTextAsync(path, """
            {"check_date": "2027-02-01", "expiring_days": 60, "model": "grok-4.7", "prompt_version": 1,
             "built_at": "2027-01-31T00:00:00+00:00", "summary": {},
             "items": [{"what": "Calibration", "holder": "SE-01 (SAMPLE-GD-1101)", "kind": "calibration", "date_type": "due",
               "date": "2027-01-12", "quote": "SE-01 | 4-gas detector | 12/01/2027", "column": "Calibration due",
               "page": 1, "sheet": "Safety equipment", "section": null, "file": "plant register.xlsx",
               "document_number": "IVH-HSE-REG-003", "due": "2027-01-12", "derived": false, "rule": null,
               "status": "expired", "sources": [{"file": "plant register.xlsx", "page": 1, "sheet": "Safety equipment"}],
               "replaced_by": null}],
             "dropped": []}
            """);

        var register = await new FileExpiryStore(new ExpiryOptions(path, 60, Pack.CheckDate)).LoadAsync();

        var item = Assert.Single(register.Items);
        Assert.Equal(("calibration", "due", "2027-01-12", "IVH-HSE-REG-003", "Safety equipment"),
            (item.Kind, item.DateType, item.Due, item.DocumentNumber, item.Sheet));
    }

    [Fact]
    public async Task AMissingRegisterSaysHowToBuildIt()
    {
        var store = new FileExpiryStore(new ExpiryOptions(Path.Combine(_dir.FullName, "none.json"), 60, Pack.CheckDate));
        var e = await Assert.ThrowsAsync<RegisterNotBuiltException>(() => store.LoadAsync());
        Assert.Contains("uv run python -m expiries", e.Message, StringComparison.Ordinal);
    }
}

public class ExpiryEndpointTests(WebApplicationFactory<Program> factory) : IClassFixture<WebApplicationFactory<Program>>
{
    private HttpClient Client(IExpiryStore store) => factory.WithWebHostBuilder(b => b.WithSignInOff().ConfigureTestServices(services =>
    {
        services.AddSingleton(new ExpiryOptions("/nowhere", ExpiryOptions.Days, Pack.CheckDate));
        services.AddSingleton(store);
    })).CreateClient();

    [Fact]
    public async Task ReturnsTheRegister()
    {
        using var client = Client(new FakeExpiryStore(ExpiryServiceTests.Item("First aid", "2026-11-12")));
        var register = await client.GetFromJsonAsync<ExpiryRegister>("/expiries?status=expired");
        Assert.Equal("expired", Assert.Single(register!.Items).Status);
    }

    [Fact]
    public async Task TakesACheckDate()
    {
        using var client = Client(new FakeExpiryStore(ExpiryServiceTests.Item("Heights", "2027-03-01")));
        var register = await client.GetFromJsonAsync<ExpiryRegister>("/expiries?checkDate=2027-02-27");
        Assert.Equal(new DateOnly(2027, 2, 27), register!.CheckDate);
        Assert.Equal(2, Assert.Single(register.Items).DaysLeft);
    }

    [Theory]
    [InlineData("/expiries?days=-1")]
    [InlineData("/expiries?days=400")]
    [InlineData("/expiries?status=overdue")]
    [InlineData("/expiries?checkDate=01/02/2027")]
    [InlineData("/expiries?checkDate=2027-02-30")]
    [InlineData("/expiries?checkDate=1027-02-01")]
    public async Task BadParametersAreBadRequests(string url)
    {
        using var client = Client(new FakeExpiryStore());
        using var response = await client.GetAsync(new Uri(url, UriKind.Relative));
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task NoRegisterIsNotFound()
    {
        using var client = Client(new FileExpiryStore(new ExpiryOptions("/nowhere/register.json", 60, Pack.CheckDate)));
        using var response = await client.GetAsync(new Uri("/expiries", UriKind.Relative));
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }
}
