namespace PackCheck.Api.Gaps;

public static class GapEndpoints
{
    public static IServiceCollection AddPackCheckGaps(this IServiceCollection services, IConfiguration configuration, string contentRoot)
    {
        services.AddSingleton(_ => GapOptions.FromConfiguration(configuration, contentRoot));
        services.AddSingleton<IRequirementStore, FileRequirementStore>();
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
                return Results.Ok(await gaps.CheckAsync(document, request.Ids, cancellationToken).ConfigureAwait(false));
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
        return app;
    }
}
