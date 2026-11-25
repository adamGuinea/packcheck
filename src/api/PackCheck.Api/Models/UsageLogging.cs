using System.Diagnostics;
using Microsoft.Extensions.AI;

namespace PackCheck.Api.Models;

/// <summary>
/// Logs deployment, tokens and latency for every chat call (#13). Output is counted as total minus input:
/// reasoning models bill their hidden thinking as output, and some (Grok) leave it out of the output count.
/// </summary>
public sealed partial class UsageLoggingChatClient(IChatClient inner, string deployment, ILogger logger)
    : DelegatingChatClient(inner)
{
    public override async Task<ChatResponse> GetResponseAsync(
        IEnumerable<ChatMessage> messages,
        ChatOptions? options = null,
        CancellationToken cancellationToken = default)
    {
        var started = Stopwatch.GetTimestamp();
        var response = await base.GetResponseAsync(messages, options, cancellationToken).ConfigureAwait(false);
        var elapsedMs = (long)Stopwatch.GetElapsedTime(started).TotalMilliseconds;
        var usage = ModelUsage.From(response.Usage);
        LogChat(logger, deployment, response.ModelId, usage.InputTokens, usage.OutputTokens, usage.ReasoningTokens, elapsedMs);
        return response;
    }

    [LoggerMessage(Level = LogLevel.Information,
        Message = "chat {Deployment} ({Model}): {InputTokens} in, {OutputTokens} out ({ReasoningTokens} reasoning), {ElapsedMs} ms")]
    private static partial void LogChat(ILogger logger, string deployment, string? model, long inputTokens, long outputTokens,
        long reasoningTokens, long elapsedMs);
}

/// <summary>Logs deployment, tokens and latency for every embedding call (#13).</summary>
public sealed partial class UsageLoggingEmbeddingGenerator(
    IEmbeddingGenerator<string, Embedding<float>> inner, string deployment, ILogger logger)
    : DelegatingEmbeddingGenerator<string, Embedding<float>>(inner)
{
    public override async Task<GeneratedEmbeddings<Embedding<float>>> GenerateAsync(
        IEnumerable<string> values,
        EmbeddingGenerationOptions? options = null,
        CancellationToken cancellationToken = default)
    {
        var started = Stopwatch.GetTimestamp();
        var result = await base.GenerateAsync(values, options, cancellationToken).ConfigureAwait(false);
        var elapsedMs = (long)Stopwatch.GetElapsedTime(started).TotalMilliseconds;
        var inputTokens = result.Usage?.InputTokenCount ?? 0;
        LogEmbedding(logger, deployment, result.Count, inputTokens, elapsedMs);
        return result;
    }

    [LoggerMessage(Level = LogLevel.Information,
        Message = "embedding {Deployment}: {Count} texts, {InputTokens} in, {ElapsedMs} ms")]
    private static partial void LogEmbedding(ILogger logger, string deployment, int count, long inputTokens, long elapsedMs);
}

/// <summary>Token counts for one call, with output as billed (reasoning included).</summary>
public readonly record struct ModelUsage(long InputTokens, long OutputTokens, long ReasoningTokens)
{
    public static ModelUsage From(UsageDetails? usage)
    {
        if (usage is null)
        {
            return default;
        }

        var input = usage.InputTokenCount ?? 0;
        var output = usage.TotalTokenCount is { } total ? total - input : usage.OutputTokenCount ?? 0;
        return new ModelUsage(input, output, usage.ReasoningTokenCount ?? 0);
    }
}
