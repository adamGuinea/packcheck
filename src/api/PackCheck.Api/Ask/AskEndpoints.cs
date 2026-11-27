using Azure.Core;
using Microsoft.Extensions.AI;

namespace PackCheck.Api.Ask;

public static class AskEndpoints
{
    public const int MaxQuestionLength = 1000;

    public static IServiceCollection AddPackCheckAsk(this IServiceCollection services, IConfiguration configuration)
    {
        services.AddSingleton(_ => AskOptions.FromConfiguration(configuration));
        services.AddSingleton<IPackSearch>(sp => new AzurePackSearch(
            SearchSettings.FromConfiguration(configuration).CreateClient(sp.GetRequiredService<TokenCredential>()),
            sp.GetRequiredService<IEmbeddingGenerator<string, Embedding<float>>>()));
        services.AddSingleton<AskService>();
        return services;
    }

    public static IEndpointRouteBuilder MapAsk(this IEndpointRouteBuilder app)
    {
        app.MapPost("/ask", async (AskRequest request, AskService ask, CancellationToken cancellationToken) =>
        {
            var question = request.Question?.Trim();
            if (string.IsNullOrEmpty(question) || question.Length > MaxQuestionLength)
            {
                return Results.ValidationProblem(new Dictionary<string, string[]>
                {
                    ["question"] = [$"Ask a question of 1 to {MaxQuestionLength} characters."],
                });
            }

            try
            {
                return Results.Ok(await ask.AskAsync(question, cancellationToken).ConfigureAwait(false));
            }
            catch (ModelReplyException e)
            {
                return Results.Problem(e.Message, statusCode: StatusCodes.Status502BadGateway, title: "Unusable model reply");
            }
        })
        .RequireAuthorization(Auth.AuthSetup.Policy)
        .WithName("Ask")
        .WithSummary("Answer a question from the pack, with citations")
        .WithDescription("Hybrid search for the passages, then the chat model answers only from them. Returns 'Not found in this pack.' when they don't answer it.");
        return app;
    }
}
