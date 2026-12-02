using System.ClientModel.Primitives;
using System.Text.Json;

namespace PackCheck.Api.Models;

/// <summary>
/// Azure sometimes answers grok-4.7 with a 200 that has no choices and no usage, in bursts (#43, LLM-9). The OpenAI SDK
/// then fails with "Index was out of range" while reading the reply, so the check has to happen here, on the HTTP
/// reply, before the SDK reads it. Waits 10, 30 and 60 seconds and sends the request again, like the Python client.
/// </summary>
public sealed partial class EmptyReplyRetryPolicy(
    string deployment,
    ILogger logger,
    IReadOnlyList<TimeSpan>? waits = null,
    Func<TimeSpan, CancellationToken, Task>? delay = null) : PipelinePolicy
{
    public static readonly IReadOnlyList<TimeSpan> DefaultWaits =
        [TimeSpan.FromSeconds(10), TimeSpan.FromSeconds(30), TimeSpan.FromSeconds(60)];

    private readonly IReadOnlyList<TimeSpan> waits = waits ?? DefaultWaits;
    private readonly Func<TimeSpan, CancellationToken, Task> delay = delay ?? Task.Delay;

    public override void Process(PipelineMessage message, IReadOnlyList<PipelinePolicy> pipeline, int currentIndex) =>
        ProcessAsync(message, pipeline, currentIndex).AsTask().GetAwaiter().GetResult();

    public override async ValueTask ProcessAsync(PipelineMessage message, IReadOnlyList<PipelinePolicy> pipeline,
        int currentIndex)
    {
        ArgumentNullException.ThrowIfNull(message);
        for (var attempt = 0; ; attempt++)
        {
            await ProcessNextAsync(message, pipeline, currentIndex).ConfigureAwait(false);
            if (!IsEmptyReply(message.Response))
            {
                return;
            }

            if (attempt == waits.Count)
            {
                throw new InvalidOperationException($"{deployment} sent an empty reply {attempt + 1} times");
            }

            LogEmpty(logger, deployment, (int)waits[attempt].TotalSeconds);
            await delay(waits[attempt], message.CancellationToken).ConfigureAwait(false);
        }
    }

    /// <summary>A successful chat completion with an empty "choices" list. Anything else is left to the SDK.</summary>
    public static bool IsEmptyReply(PipelineResponse? response)
    {
        if (response is not { Status: 200 })
        {
            return false;
        }

        try
        {
            using var body = JsonDocument.Parse(response.Content);
            return body.RootElement.ValueKind == JsonValueKind.Object
                && body.RootElement.TryGetProperty("choices", out var choices)
                && choices.ValueKind == JsonValueKind.Array
                && choices.GetArrayLength() == 0;
        }
        catch (JsonException)
        {
            return false;
        }
    }

    [LoggerMessage(Level = LogLevel.Warning, Message = "{Deployment} sent an empty reply; asking again in {Seconds} s")]
    private static partial void LogEmpty(ILogger logger, string deployment, int seconds);
}
