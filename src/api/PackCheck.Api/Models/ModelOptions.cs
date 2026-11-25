namespace PackCheck.Api.Models;

/// <summary>
/// Which models the API calls (#13). Read from the same flat settings as the Python side
/// (.env locally, app settings in Azure), so one set of names works everywhere.
/// </summary>
public sealed class ModelOptions
{
    public const string AzureOpenAi = "azure-openai";
    public const string FoundryClaude = "foundry-claude";

    /// <summary><c>azure-openai</c>: any deployment on Azure's OpenAI-compatible v1 API (OpenAI, Grok, Cohere).</summary>
    public string Provider { get; init; } = AzureOpenAi;

    /// <summary>The Foundry resource, e.g. https://ai-packcheck-xyz.openai.azure.com/.</summary>
    public Uri? Endpoint { get; init; }

    public string? ChatDeployment { get; init; }

    public string? EmbeddingDeployment { get; init; }

    public int EmbeddingDimensions { get; init; } = 1536;

    public static ModelOptions FromConfiguration(IConfiguration configuration)
    {
        ArgumentNullException.ThrowIfNull(configuration);
        return new ModelOptions
        {
            Provider = Value(configuration, "MODEL_PROVIDER") ?? AzureOpenAi,
            Endpoint = Uri.TryCreate(Value(configuration, "AZURE_OPENAI_ENDPOINT"), UriKind.Absolute, out var uri) ? uri : null,
            ChatDeployment = Value(configuration, "AZURE_OPENAI_CHAT_DEPLOYMENT"),
            EmbeddingDeployment = Value(configuration, "AZURE_OPENAI_EMBEDDING_DEPLOYMENT"),
            EmbeddingDimensions = int.TryParse(Value(configuration, "AZURE_OPENAI_EMBEDDING_DIMENSIONS"), out var d) ? d : 1536,
        };
    }

    /// <summary>The v1 API base address: {endpoint}/openai/v1/.</summary>
    public Uri V1Endpoint => new(Required(Endpoint, "AZURE_OPENAI_ENDPOINT"), "openai/v1/");

    public string RequiredChatDeployment => Required(ChatDeployment, "AZURE_OPENAI_CHAT_DEPLOYMENT");

    public string RequiredEmbeddingDeployment => Required(EmbeddingDeployment, "AZURE_OPENAI_EMBEDDING_DEPLOYMENT");

    public void EnsureSupportedProvider()
    {
        if (Provider == AzureOpenAi)
        {
            return;
        }

        throw Provider == FoundryClaude
            ? new NotSupportedException("MODEL_PROVIDER=foundry-claude is planned for the model comparison (#27) but not built yet.")
            : new InvalidOperationException($"MODEL_PROVIDER must be {AzureOpenAi} or {FoundryClaude}, not '{Provider}'.");
    }

    // Placeholders from .env.example ("<resource>") count as not set.
    private static string? Value(IConfiguration configuration, string key) =>
        configuration[key] is { } v && !string.IsNullOrWhiteSpace(v) && !v.Contains('<', StringComparison.Ordinal) ? v.Trim() : null;

    private static T Required<T>(T? value, string key)
        where T : class =>
        value ?? throw new InvalidOperationException($"Set {key} (in .env locally; see .env.example).");
}
