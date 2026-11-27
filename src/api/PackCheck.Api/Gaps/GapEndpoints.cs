using System.Text.RegularExpressions;

namespace PackCheck.Api.Gaps;

public static partial class GapEndpoints
{
    [GeneratedRegex("^[a-z0-9][a-z0-9-]{0,63}$")]
    private static partial Regex DocumentIdPattern();

    public static IServiceCollection AddPackCheckGaps(this IServiceCollection services, IConfiguration configuration, string contentRoot)
    {
        services.AddSingleton(_ => GapOptions.FromConfiguration(configuration, contentRoot));
        services.AddSingleton<IRequirementStore, FileRequirementStore>();
        services.AddSingleton<IGapReportStore>(_ => FileGapReportStore.FromConfiguration(configuration, contentRoot));
        services.AddSingleton<GapRunner>();
        services.AddSingleton<IPackFindingStore>(_ => FilePackFindingStore.FromConfiguration(configuration, contentRoot));
        services.AddSingleton<GapService>();
        return services;
    }

    public static IEndpointRouteBuilder MapGaps(this IEndpointRouteBuilder app)
    {
        app.MapPost("/gaps", async (GapRequest request, GapService gaps, CancellationToken cancellationToken) =>
        {
            var document = request.Document?.Trim();
            if (string.IsNullOrEmpty(document))
            {
                return Results.ValidationProblem(new Dictionary<string, string[]>
                {
                    ["document"] = ["Name the principal document, e.g. qh-hs-gui-001."],
                });
            }

            try
            {
                return Results.Ok(await gaps.CheckAsync(document, request.Ids, cancellationToken: cancellationToken).ConfigureAwait(false));
            }
            catch (UnknownDocumentException e)
            {
                return Results.Problem(e.Message, statusCode: StatusCodes.Status404NotFound, title: "Unknown document or requirement");
            }
        })
        .RequireAuthorization(Auth.AuthSetup.Policy)
        .WithName("CheckGaps")
        .WithSummary("Check the pack against a principal document's requirements")
        .WithDescription("For each extracted requirement: search the pack, then the chat model gives Met / Partial / Missing / Expired, whether it applies, a reason and citations. Takes a few minutes for a whole document.");

        // The extracted principal documents, each with its latest saved check (GAP-12).
        app.MapGet("/principals", async (IRequirementStore store, IGapReportStore reports, CancellationToken cancellationToken) =>
        {
            var list = new List<Principal>();
            foreach (var id in store.Documents())
            {
                var set = await store.LoadAsync(id, cancellationToken).ConfigureAwait(false);
                var last = await reports.LatestAsync(id, cancellationToken).ConfigureAwait(false);
                list.Add(new Principal(id, set.Source.Title, set.Source.Publisher, set.Requirements.Count, set.Model,
                    last?.CheckedAt, last?.Summary));
            }

            return Results.Ok(list);
        })
        .RequireAuthorization(Auth.AuthSetup.Policy)
        .WithName("Principals")
        .WithSummary("The principal documents whose requirements have been extracted");

        // The latest finished check for a document, without running one (GAP-12).
        app.MapGet("/gaps/reports/{document}", async (string document, IGapReportStore reports, CancellationToken cancellationToken) =>
        {
            var report = DocumentIdPattern().IsMatch(document)
                ? await reports.LatestAsync(document, cancellationToken).ConfigureAwait(false)
                : null;
            return report is null
                ? Results.Problem($"No saved check for '{document}' yet.", statusCode: StatusCodes.Status404NotFound, title: "No report")
                : Results.Ok(report);
        })
        .RequireAuthorization(Auth.AuthSetup.Policy)
        .WithName("LatestGapReport")
        .WithSummary("The latest saved gap matrix for a principal document");

        // The latest saved check as a CSV file or a PDF report (#24, PDF-1 to PDF-3).
        app.MapGet("/gaps/reports/{document}/export.{format}", async (string document, string format, IGapReportStore reports,
            CancellationToken cancellationToken) =>
        {
            if (format is not ("csv" or "pdf"))
            {
                return Results.NotFound();
            }

            var report = DocumentIdPattern().IsMatch(document)
                ? await reports.LatestAsync(document, cancellationToken).ConfigureAwait(false)
                : null;
            if (report is null)
            {
                return Results.Problem($"No saved check for '{document}' yet.", statusCode: StatusCodes.Status404NotFound, title: "No report");
            }

            return format == "csv"
                ? Results.File(GapExport.Csv(report), "text/csv; charset=utf-8", GapExport.FileName(report, "csv"))
                : Results.File(GapExport.Pdf(report), "application/pdf", GapExport.FileName(report, "pdf"));
        })
        .RequireAuthorization(Auth.AuthSetup.Policy)
        .WithName("ExportGapReport")
        .WithSummary("The latest saved gap matrix as CSV or PDF");

        // Start a check in the background, then poll it (GAP-11).
        app.MapPost("/gaps/runs", (GapRequest request, IRequirementStore store, GapRunner runner) =>
        {
            var document = request.Document?.Trim();
            if (string.IsNullOrEmpty(document) || !store.Documents().Contains(document, StringComparer.Ordinal))
            {
                return Results.Problem($"No extracted requirements for '{document}'.", statusCode: StatusCodes.Status404NotFound,
                    title: "Unknown document");
            }

            var run = runner.Start(document);
            return Results.Accepted($"/gaps/runs/{run.Id}", run);
        })
        .RequireAuthorization(Auth.AuthSetup.Policy)
        .WithName("StartGapRun")
        .WithSummary("Start a gap check in the background; poll GET /gaps/runs/{id}");

        app.MapGet("/gaps/runs/{id}", (string id, GapRunner runner) =>
            runner.Get(id) is { } run ? Results.Ok(run) : Results.NotFound())
        .RequireAuthorization(Auth.AuthSetup.Policy)
        .WithName("GapRun")
        .WithSummary("How far a background gap check has got");

        return app;
    }
}
