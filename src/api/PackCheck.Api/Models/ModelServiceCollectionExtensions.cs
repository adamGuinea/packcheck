using System.ClientModel.Primitives;
using Azure.Core;
using Azure.Identity;
using Microsoft.Extensions.AI;
using OpenAI;

namespace PackCheck.Api.Models;

/// <summary>
/// Registers the chat and embedding models behind Microsoft.Extensions.AI's <see cref="IChatClient"/> and
/// <see cref="IEmbeddingGenerator{TInput, TEmbedding}"/> (#13). Which model is configuration, not code.
/// Nothing connects until a model is first used, so the app starts (and /health works) without model settings.
/// </summary>
public static class ModelServiceCollectionExtensions
{
    private const string Scope = "https://cognitiveservices.azure.com/.default";

    public static IServiceCollection AddPackCheckModels(this IServiceCollection services, IConfiguration configuration)
    {
        services.AddSingleton(_ => ModelOptions.FromConfiguration(configuration));
        services.AddSingleton<TokenCredential>(_ => new DefaultAzureCredential());
        services.AddSingleton(sp =>
        {
            var options = sp.GetRequiredService<ModelOptions>();
            options.EnsureSupportedProvider();
            // Entra ID token on every request; no keys. The constructor that takes an authentication
            // policy is marked experimental (OPENAI001), but it's how Microsoft documents keyless calls
            // to Azure's v1 endpoint. Pinned package versions keep it from changing under us.
            var auth = new BearerTokenPolicy(sp.GetRequiredService<TokenCredential>(), Scope);
#pragma warning disable OPENAI001
            return new OpenAIClient(auth, new OpenAIClientOptions { Endpoint = options.V1Endpoint });
#pragma warning restore OPENAI001
        });
        services.AddSingleton<IChatClient>(sp =>
        {
            var options = sp.GetRequiredService<ModelOptions>();
            var deployment = options.RequiredChatDeployment;
            var inner = sp.GetRequiredService<OpenAIClient>().GetChatClient(deployment).AsIChatClient();
            return new UsageLoggingChatClient(inner, deployment, Logger(sp));
        });
        services.AddSingleton<IEmbeddingGenerator<string, Embedding<float>>>(sp =>
        {
            var options = sp.GetRequiredService<ModelOptions>();
            var deployment = options.RequiredEmbeddingDeployment;
            var inner = sp.GetRequiredService<OpenAIClient>().GetEmbeddingClient(deployment)
                .AsIEmbeddingGenerator(options.EmbeddingDimensions);
            return new UsageLoggingEmbeddingGenerator(inner, deployment, Logger(sp));
        });
        return services;
    }

    private static ILogger Logger(IServiceProvider sp) =>
        sp.GetRequiredService<ILoggerFactory>().CreateLogger("PackCheck.Models");
}
