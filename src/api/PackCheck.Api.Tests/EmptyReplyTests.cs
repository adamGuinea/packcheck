using System.ClientModel;
using System.ClientModel.Primitives;
using System.Net;
using System.Text;
using Microsoft.Extensions.AI;
using Microsoft.Extensions.Logging.Abstractions;
using OpenAI;
using PackCheck.Api.Models;

namespace PackCheck.Api.Tests;

/// <summary>Azure sometimes answers grok-4.7 with a 200 that has no choices and no usage, in bursts (#43, LLM-9).</summary>
public class EmptyReplyTests
{
    private const string Empty = """{"id":"x","object":"chat.completion","created":0,"model":"grok-4.7","choices":[]}""";
    private const string Answer = """
        {"id":"x","object":"chat.completion","created":0,"model":"grok-4.7","choices":[{"index":0,
         "message":{"role":"assistant","content":"ok"},"finish_reason":"stop"}],
         "usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}}
        """;

    /// <summary>Answers with each body in turn, then repeats the last.</summary>
    private sealed class Replies(params string[] bodies) : HttpMessageHandler
    {
        public int Calls { get; private set; }

        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            var body = bodies[Math.Min(Calls++, bodies.Length - 1)];
            return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(body, Encoding.UTF8, "application/json"),
            });
        }
    }

    private static IChatClient Sdk(HttpMessageHandler handler, EmptyReplyRetryPolicy? policy = null)
    {
        var options = new OpenAIClientOptions
        {
            Endpoint = new Uri("https://example.test/openai/v1/"),
            Transport = new HttpClientPipelineTransport(new HttpClient(handler)),
        };
        if (policy is not null)
        {
            options.AddPolicy(policy, PipelinePosition.PerCall);
        }

        return new OpenAIClient(new ApiKeyCredential("test"), options).GetChatClient("grok-4.7").AsIChatClient();
    }

    private static EmptyReplyRetryPolicy Policy(List<TimeSpan> waited) =>
        new("grok-4.7", NullLogger.Instance, delay: (wait, _) =>
        {
            waited.Add(wait);
            return Task.CompletedTask;
        });

    [Fact]
    public async Task WithoutTheRetryTheSdkFailsWithIndexOutOfRange()
    {
        using var chat = Sdk(new Replies(Empty));
        await Assert.ThrowsAsync<ArgumentOutOfRangeException>(() => chat.GetResponseAsync("q"));
    }

    [Fact]
    public async Task EmptyRepliesAreAskedAgainAfterAWait()
    {
        var waited = new List<TimeSpan>();
        using var handler = new Replies(Empty, Empty, Answer);
        using var chat = Sdk(handler, Policy(waited));

        var response = await chat.GetResponseAsync("q");

        Assert.Equal("ok", response.Text);
        Assert.Equal(3, handler.Calls);
        Assert.Equal([TimeSpan.FromSeconds(10), TimeSpan.FromSeconds(30)], waited);
    }

    [Fact]
    public async Task AfterTheLastWaitItFailsWithAClearMessage()
    {
        var waited = new List<TimeSpan>();
        using var handler = new Replies(Empty);
        using var chat = Sdk(handler, Policy(waited));

        var e = await Assert.ThrowsAsync<InvalidOperationException>(() => chat.GetResponseAsync("q"));

        Assert.Equal("grok-4.7 sent an empty reply 4 times", e.Message);
        Assert.Equal(4, handler.Calls);
        Assert.Equal(3, waited.Count);
    }

    [Fact]
    public async Task OrdinaryRepliesPassStraightThrough()
    {
        var waited = new List<TimeSpan>();
        using var handler = new Replies(Answer);
        using var chat = Sdk(handler, Policy(waited));

        Assert.Equal("ok", (await chat.GetResponseAsync("q")).Text);
        Assert.Equal(1, handler.Calls);
        Assert.Empty(waited);
    }
}
