using System.Text.Json;
using Microsoft.Extensions.AI;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using PackCheck.Api.Models;

namespace PackCheck.Api.Tests;

/// <summary>A test that calls the real models. Skipped unless PACKCHECK_LIVE_MODELS=1 (it costs a cent or so).</summary>
public sealed class LiveFactAttribute : FactAttribute
{
    public LiveFactAttribute()
    {
        if (Environment.GetEnvironmentVariable("PACKCHECK_LIVE_MODELS") != "1")
        {
            Skip = "Calls the real models: set PACKCHECK_LIVE_MODELS=1 (needs az login and .env).";
        }
    }
}

public class LiveModelTests
{
    private static ServiceProvider Services()
    {
        var configuration = new ConfigurationManager();
        configuration.AddEnvironmentVariables();
        configuration.AddDotEnv(AppContext.BaseDirectory);
        var services = new ServiceCollection().AddLogging();
        services.AddPackCheckModels(configuration);
        return services.BuildServiceProvider();
    }

    [LiveFact]
    public async Task ChatModelReturnsStrictJson()
    {
        using var services = Services();
        var chat = services.GetRequiredService<IChatClient>();
        var schema = JsonElement.Parse("""
            {"type":"object","properties":{"answer":{"type":"string"},"citations":{"type":"array","items":{"type":"integer"}}},
             "required":["answer","citations"],"additionalProperties":false}
            """);
        var options = new ChatOptions { ResponseFormat = ChatResponseFormat.ForJsonSchema(schema, "answer") };

        var response = await chat.GetResponseAsync(
        [
            new ChatMessage(ChatRole.System, "Answer only from the numbered passages and cite them by number."),
            new ChatMessage(ChatRole.User, "[1] WorkCover COC.pdf p1: Period of insurance 1 July 2026 to 30 June 2027.\n\nWhen does WorkCover expire?"),
        ], options);

        using var json = JsonDocument.Parse(response.Text);
        Assert.Contains("2027", json.RootElement.GetProperty("answer").GetString(), StringComparison.Ordinal);
        Assert.Equal(1, json.RootElement.GetProperty("citations")[0].GetInt32());
        Assert.True(ModelUsage.From(response.Usage).OutputTokens > 0);
    }

    [LiveFact]
    public async Task EmbeddingModelReturnsTheConfiguredDimensions()
    {
        using var services = Services();
        var embedder = services.GetRequiredService<IEmbeddingGenerator<string, Embedding<float>>>();

        var vectors = await embedder.GenerateAsync(["forklift licence"]);

        Assert.Equal(services.GetRequiredService<ModelOptions>().EmbeddingDimensions, Assert.Single(vectors).Vector.Length);
    }
}
