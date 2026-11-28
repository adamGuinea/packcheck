using System.Globalization;
using System.Text.Json;
using PackCheck.Api.Ask;

namespace PackCheck.Api.Expiries;

/// <summary>One dated item as `uv run python -m expiries` wrote it (expiries/README.md); read with snake_case names.</summary>
public sealed record StoredExpiry(
    string What,
    string Holder,
    string Kind,
    string DateType,
    string Date,
    string Due,
    bool Derived,
    string? Rule,
    string? ReplacedBy,
    string Quote,
    string? Column,
    string File,
    string? DocumentNumber,
    int? Page,
    string? Sheet,
    string? Section,
    IReadOnlyList<ExpirySource> Sources);

public sealed record ExpirySource(string File, int? Page, string? Sheet);

public sealed record StoredRegister(string CheckDate, string? Model, string? BuiltAt, IReadOnlyList<StoredExpiry> Items);

/// <summary>
/// A dated item with its status at the check date: "expired", "expiring" (within the window) or "current", and the days
/// from the check date to the due date (negative once it has passed).
/// </summary>
public sealed record ExpiryItem(
    string What,
    string Holder,
    string Kind,
    string DateType,
    string Date,
    string Due,
    bool Derived,
    string? Rule,
    string Status,
    int DaysLeft,
    string? ReplacedBy,
    string Quote,
    string? Column,
    IReadOnlyList<ExpirySource> Sources,
    string File,
    string? DocumentNumber,
    int? Page,
    string? Sheet,
    string? Section);

public sealed record ExpirySummary(int Items, int Expired, int Expiring, int Current, int ExpiredNotReplaced, int Derived);

public sealed record ExpiryRegister(DateOnly CheckDate, int ExpiringDays, string? Model, string? BuiltAt, ExpirySummary Summary,
    IReadOnlyList<ExpiryItem> Items);

/// <summary>Where the register is, and the default "expiring" window.</summary>
public sealed record ExpiryOptions(string RegisterPath, int DefaultDays, DateOnly CheckDate)
{
    public const int Days = 60;

    public static ExpiryOptions FromConfiguration(IConfiguration configuration, string contentRoot)
    {
        ArgumentNullException.ThrowIfNull(configuration);
        var path = configuration["PACKCHECK_EXPIRY_REGISTER"];
        if (string.IsNullOrWhiteSpace(path))
        {
            var root = DotEnv.Find(contentRoot)?.DirectoryName ?? contentRoot;
            path = Path.Combine(root, "data", "cache", "expiries", "register.json");
        }

        return new ExpiryOptions(path, Days, AskOptions.FromConfiguration(configuration).CheckDate);
    }
}

public sealed class RegisterNotBuiltException(string message) : Exception(message);

public interface IExpiryStore
{
    Task<StoredRegister> LoadAsync(CancellationToken cancellationToken = default);
}

public sealed class FileExpiryStore(ExpiryOptions options) : IExpiryStore
{
    private static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };

    public async Task<StoredRegister> LoadAsync(CancellationToken cancellationToken = default)
    {
        if (!File.Exists(options.RegisterPath))
        {
            throw new RegisterNotBuiltException("The expiry register hasn't been built. Run: uv run python -m expiries");
        }

        var stream = File.OpenRead(options.RegisterPath);
        await using (stream.ConfigureAwait(false))
        {
            return await JsonSerializer.DeserializeAsync<StoredRegister>(stream, Json, cancellationToken).ConfigureAwait(false)
                ?? throw new RegisterNotBuiltException($"{options.RegisterPath} is empty.");
        }
    }
}

/// <summary>
/// The expiry register (#19): every expiry and due date in the pack, built offline from the documents (EXP-1), with its
/// status worked out here against the check date and the chosen window, so changing either needs no rebuild.
/// </summary>
public sealed class ExpiryService(IExpiryStore store, ExpiryOptions options)
{
    public const string Expired = "expired";
    public const string Expiring = "expiring";
    public const string Current = "current";

    public static string StatusFor(DateOnly due, DateOnly checkDate, int days) =>
        due < checkDate ? Expired : due.DayNumber - checkDate.DayNumber <= days ? Expiring : Current;

    public async Task<ExpiryRegister> GetAsync(int? days = null, string? status = null, DateOnly? checkDate = null,
        CancellationToken cancellationToken = default)
    {
        var window = days ?? options.DefaultDays;
        var asAt = checkDate ?? options.CheckDate;
        var stored = await store.LoadAsync(cancellationToken).ConfigureAwait(false);
        var items = stored.Items.Select(i =>
        {
            var due = DateOnly.ParseExact(i.Due, "yyyy-MM-dd", CultureInfo.InvariantCulture);
            // A replacement only counts if it's still in date at this check date.
            var replaced = i.ReplacedBy is { } r && DateOnly.ParseExact(r, "yyyy-MM-dd", CultureInfo.InvariantCulture) >= asAt
                ? r
                : null;
            var s = StatusFor(due, asAt, window);
            return new ExpiryItem(i.What, i.Holder, i.Kind, i.DateType, i.Date, i.Due, i.Derived, i.Rule, s, due.DayNumber - asAt.DayNumber,
                s == Expired ? replaced : null, i.Quote, i.Column, i.Sources, i.File, i.DocumentNumber, i.Page, i.Sheet, i.Section);
        }).ToList();

        var summary = new ExpirySummary(
            items.Count,
            items.Count(i => i.Status == Expired),
            items.Count(i => i.Status == Expiring),
            items.Count(i => i.Status == Current),
            items.Count(i => i.Status == Expired && i.ReplacedBy is null),
            items.Count(i => i.Derived));
        var shown = string.IsNullOrWhiteSpace(status) ? items : items.Where(i => i.Status == status).ToList();
        return new ExpiryRegister(asAt, window, stored.Model, stored.BuiltAt, summary, shown);
    }
}

public static class ExpiryEndpoints
{
    public const int MaxDays = 365;

    /// <summary>The check dates the API accepts: wide enough for any pack, narrow enough to catch a mistyped year.</summary>
    public static readonly DateOnly EarliestCheckDate = new(2000, 1, 1);
    public static readonly DateOnly LatestCheckDate = new(2100, 12, 31);

    public static IServiceCollection AddPackCheckExpiries(this IServiceCollection services, IConfiguration configuration, string contentRoot)
    {
        services.AddSingleton(_ => ExpiryOptions.FromConfiguration(configuration, contentRoot));
        services.AddSingleton<IExpiryStore, FileExpiryStore>();
        services.AddSingleton<ExpiryService>();
        return services;
    }

    public static IEndpointRouteBuilder MapExpiries(this IEndpointRouteBuilder app)
    {
        app.MapGet("/expiries", async (int? days, string? status, string? checkDate, ExpiryService expiries,
            CancellationToken cancellationToken) =>
        {
            DateOnly? asAt = null;
            if (!string.IsNullOrWhiteSpace(checkDate))
            {
                if (!DateOnly.TryParseExact(checkDate, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var d)
                    || d < EarliestCheckDate || d > LatestCheckDate)
                {
                    return Results.ValidationProblem(new Dictionary<string, string[]>
                    {
                        ["checkDate"] = [$"Use a date written yyyy-MM-dd, from {EarliestCheckDate:yyyy-MM-dd} to {LatestCheckDate:yyyy-MM-dd}."],
                    });
                }

                asAt = d;
            }

            if (days is < 0 or > MaxDays)
            {
                return Results.ValidationProblem(new Dictionary<string, string[]> { ["days"] = [$"Use 0 to {MaxDays} days."] });
            }

            if (status is not (null or ExpiryService.Expired or ExpiryService.Expiring or ExpiryService.Current))
            {
                return Results.ValidationProblem(new Dictionary<string, string[]>
                {
                    ["status"] = ["Use expired, expiring or current."],
                });
            }

            try
            {
                return Results.Ok(await expiries.GetAsync(days, status, asAt, cancellationToken).ConfigureAwait(false));
            }
            catch (RegisterNotBuiltException e)
            {
                return Results.Problem(e.Message, statusCode: StatusCodes.Status404NotFound, title: "No expiry register");
            }
        })
        .RequireAuthorization(Auth.AuthSetup.Policy)
        .WithName("Expiries")
        .WithSummary("Every expiry and due date in the pack, with its status at the check date")
        .WithDescription("Built offline by `uv run python -m expiries`. Status: expired, expiring (within `days`, default 60) or current, as at `checkDate` (yyyy-MM-dd, default the configured check date). Soonest first.");
        return app;
    }
}
