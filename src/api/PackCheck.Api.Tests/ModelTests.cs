using Microsoft.Extensions.AI;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using PackCheck.Api;
using PackCheck.Api.Models;

namespace PackCheck.Api.Tests;

public class ModelOptionsTests
{
    private static IConfiguration Config(params (string Key, string? Value)[] values) =>
        new ConfigurationBuilder()
            .AddInMemoryCollection(values.Select(v => new KeyValuePair<string, string?>(v.Key, v.Value)))
            .Build();

    [Fact]
    public void ReadsTheSameFlatSettingsAsPython()
    {
        var options = ModelOptions.FromConfiguration(Config(
            ("AZURE_OPENAI_ENDPOINT", "https://ai-x.openai.azure.com/"),
            ("AZURE_OPENAI_CHAT_DEPLOYMENT", "grok-4.7"),
            ("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "embed-v-4-0"),
            ("AZURE_OPENAI_EMBEDDING_DIMENSIONS", "1024")));

        Assert.Equal(ModelOptions.AzureOpenAi, options.Provider);
        Assert.Equal(new Uri("https://ai-x.openai.azure.com/openai/v1/"), options.V1Endpoint);
        Assert.Equal("grok-4.7", options.RequiredChatDeployment);
        Assert.Equal("embed-v-4-0", options.RequiredEmbeddingDeployment);
        Assert.Equal(1024, options.EmbeddingDimensions);
    }

    [Fact]
    public void PlaceholdersAndBlanksCountAsMissing()
    {
        var options = ModelOptions.FromConfiguration(Config(
            ("AZURE_OPENAI_ENDPOINT", "https://<resource>.openai.azure.com/"),
            ("AZURE_OPENAI_CHAT_DEPLOYMENT", " ")));

        Assert.Contains("AZURE_OPENAI_ENDPOINT", Assert.Throws<InvalidOperationException>(() => options.V1Endpoint).Message,
            StringComparison.Ordinal);
        Assert.Contains("AZURE_OPENAI_CHAT_DEPLOYMENT",
            Assert.Throws<InvalidOperationException>(() => options.RequiredChatDeployment).Message, StringComparison.Ordinal);
        Assert.Equal(1536, options.EmbeddingDimensions);
    }

    [Fact]
    public void ClaudeIsPlannedAndUnknownProvidersAreRejected()
    {
        Assert.Throws<NotSupportedException>(() =>
            ModelOptions.FromConfiguration(Config(("MODEL_PROVIDER", "foundry-claude"))).EnsureSupportedProvider());
        Assert.Throws<InvalidOperationException>(() =>
            ModelOptions.FromConfiguration(Config(("MODEL_PROVIDER", "magic"))).EnsureSupportedProvider());
    }

    [Fact]
    public void RegisteredModelsAreWrappedForUsageLoggingWithoutConnecting()
    {
        var services = new ServiceCollection().AddLogging();
        services.AddPackCheckModels(Config(
            ("AZURE_OPENAI_ENDPOINT", "https://ai-x.openai.azure.com/"),
            ("AZURE_OPENAI_CHAT_DEPLOYMENT", "grok-4.7"),
            ("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "embed-v-4-0")));
        using var provider = services.BuildServiceProvider();

        Assert.IsType<UsageLoggingChatClient>(provider.GetRequiredService<IChatClient>());
        Assert.IsType<UsageLoggingEmbeddingGenerator>(provider.GetRequiredService<IEmbeddingGenerator<string, Embedding<float>>>());
    }

    [Fact]
    public void MissingSettingsFailWhenAModelIsFirstUsed()
    {
        var services = new ServiceCollection().AddLogging();
        services.AddPackCheckModels(Config());
        using var provider = services.BuildServiceProvider();

        var error = Assert.Throws<InvalidOperationException>(() => provider.GetRequiredService<IChatClient>());
        Assert.StartsWith("Set AZURE_OPENAI_", error.Message, StringComparison.Ordinal);
    }
}

public class UsageLoggingTests
{
    [Fact]
    public async Task LogsTokensWithReasoningCountedAsOutput()
    {
        // Grok-style usage: 10 visible output tokens, 40 hidden reasoning tokens, 150 in total.
        var usage = new UsageDetails { InputTokenCount = 100, OutputTokenCount = 10, TotalTokenCount = 150, ReasoningTokenCount = 40 };
        using var inner = new FakeChatClient(new ChatResponse(new ChatMessage(ChatRole.Assistant, "ok")) { Usage = usage, ModelId = "grok-4.7" });
        var logger = new ListLogger();
        using var client = new UsageLoggingChatClient(inner, "grok-4.7", logger);

        var response = await client.GetResponseAsync([new ChatMessage(ChatRole.User, "hi")]);

        Assert.Equal("ok", response.Text);
        Assert.Equal(new ModelUsage(100, 50, 40), ModelUsage.From(usage));
        var line = Assert.Single(logger.Messages);
        Assert.Contains("chat grok-4.7 (grok-4.7): 100 in, 50 out (40 reasoning)", line, StringComparison.Ordinal);
    }

    [Fact]
    public void UsageWithoutATotalFallsBackToTheOutputCount()
    {
        Assert.Equal(new ModelUsage(7, 3, 0), ModelUsage.From(new UsageDetails { InputTokenCount = 7, OutputTokenCount = 3 }));
        Assert.Equal(default, ModelUsage.From(null));
    }

    private sealed class FakeChatClient(ChatResponse response) : IChatClient
    {
        public Task<ChatResponse> GetResponseAsync(IEnumerable<ChatMessage> messages, ChatOptions? options = null,
            CancellationToken cancellationToken = default) => Task.FromResult(response);

        public IAsyncEnumerable<ChatResponseUpdate> GetStreamingResponseAsync(IEnumerable<ChatMessage> messages,
            ChatOptions? options = null, CancellationToken cancellationToken = default) => throw new NotSupportedException();

        public object? GetService(Type serviceType, object? serviceKey = null) => null;

        public void Dispose()
        {
        }
    }

    private sealed class ListLogger : ILogger
    {
        public List<string> Messages { get; } = [];

        public IDisposable? BeginScope<TState>(TState state)
            where TState : notnull => null;

        public bool IsEnabled(LogLevel logLevel) => true;

        public void Log<TState>(LogLevel logLevel, EventId eventId, TState state, Exception? exception,
            Func<TState, Exception?, string> formatter) => Messages.Add(formatter(state, exception));
    }
}

public class DotEnvTests
{
    [Fact]
    public void ParsesKeysAndSkipsCommentsAndBlanks()
    {
        var values = DotEnv.Parse(["# comment", "", "A=1", " B = two words ", "C=\"quoted\"", "not a setting", "D="]);

        Assert.Equal("1", values["A"]);
        Assert.Equal("two words", values["B"]);
        Assert.Equal("quoted", values["C"]);
        Assert.Equal("", values["D"]);
        Assert.Equal(4, values.Count);
    }

    [Fact]
    public void ValuesAlreadySetWin()
    {
        var dir = Directory.CreateTempSubdirectory();
        try
        {
            File.WriteAllLines(Path.Combine(dir.FullName, ".env"), ["AZURE_OPENAI_CHAT_DEPLOYMENT=from-file", "OTHER=x"]);
            var nested = Directory.CreateDirectory(Path.Combine(dir.FullName, "src", "api"));
            var configuration = new ConfigurationManager();
            configuration.AddInMemoryCollection([new("AZURE_OPENAI_CHAT_DEPLOYMENT", "from-environment")]);

            configuration.AddDotEnv(nested.FullName);

            Assert.Equal("from-environment", configuration["AZURE_OPENAI_CHAT_DEPLOYMENT"]);
            Assert.Equal("x", configuration["OTHER"]);
        }
        finally
        {
            dir.Delete(recursive: true);
        }
    }
}
