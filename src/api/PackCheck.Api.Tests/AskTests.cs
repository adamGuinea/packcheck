using System.ClientModel;
using System.ClientModel.Primitives;
using System.Net;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.AI;
using Microsoft.Extensions.DependencyInjection;
using OpenAI;
using PackCheck.Api.Ask;

namespace PackCheck.Api.Tests;

internal static class Pack
{
    public static readonly DateOnly CheckDate = new(2027, 2, 1);

    public static readonly Passage WorkCover = new("a-000", "WorkCover COC.pdf", "SAMPLE-WC-0012345", "Certificate of Currency", null,
        false, 1, null, "Certificate of Currency", "Period of insurance: 1 July 2026 to 30 June 2027.", 0.03);

    public static readonly Passage SmpRevA = new("b-000", "Safety Management Plan 2024.docx", "IVH-HSE-PLN-001", "Safety Management Plan",
        "A", true, 1, null, "Safety Management Plan > 2 Scope", "This plan covers workshop activities only.", 0.02);

    public static readonly Passage Matrix = new("c-000", "Training Matrix 2026 (current).xlsx", "IVH-HSE-REG-001", "Training Matrix",
        "F", false, 1, "Matrix", "Matrix", "Worker | LF\nW07 Dan Esposito | 14/03/2027", 0.01);
}

internal sealed class FakeSearch(params Passage[] passages) : IPackSearch
{
    public int? Top { get; private set; }

    public Task<IReadOnlyList<Passage>> SearchAsync(string question, int top, CancellationToken cancellationToken = default)
    {
        Top = top;
        return Task.FromResult<IReadOnlyList<Passage>>(passages);
    }
}

internal sealed class FakeChat(string reply) : IChatClient
{
    public List<ChatMessage> Messages { get; } = [];

    public ChatOptions? Options { get; private set; }

    public Task<ChatResponse> GetResponseAsync(IEnumerable<ChatMessage> messages, ChatOptions? options = null,
        CancellationToken cancellationToken = default)
    {
        Messages.AddRange(messages);
        Options = options;
        var usage = new UsageDetails { InputTokenCount = 900, OutputTokenCount = 30, TotalTokenCount = 230 + 900 };
        return Task.FromResult(new ChatResponse(new ChatMessage(ChatRole.Assistant, reply)) { Usage = usage, ModelId = "fake" });
    }

    public IAsyncEnumerable<ChatResponseUpdate> GetStreamingResponseAsync(IEnumerable<ChatMessage> messages, ChatOptions? options = null,
        CancellationToken cancellationToken = default) => throw new NotSupportedException();

    public object? GetService(Type serviceType, object? serviceKey = null) => null;

    public void Dispose()
    {
    }
}

public class AskServiceTests
{
    private static AskService Service(IPackSearch search, IChatClient chat) => new(search, chat, new AskOptions(8, Pack.CheckDate));

    [Fact]
    public async Task CitationsAreMappedToFilePageAndSectionAndQuotesChecked()
    {
        using var chat = new FakeChat("""
            {"found": true, "answer": "30 June 2027.", "citations": [
              {"passage": 1, "quote": "1 July 2026 to 30  June 2027"},
              {"passage": 1, "quote": "1 July 2026 to 30  June 2027"},
              {"passage": 2, "quote": "a quote that isn't there"},
              {"passage": 9, "quote": "out of range"}]}
            """);
        var search = new FakeSearch(Pack.WorkCover, Pack.SmpRevA);

        var r = await Service(search, chat).AskAsync("  When does WorkCover expire? ");

        Assert.Equal(8, search.Top);
        Assert.True(r.Found);
        Assert.Equal("30 June 2027.", r.Answer);
        Assert.Equal("When does WorkCover expire?", r.Question);
        Assert.Equal(2, r.Citations.Count);
        var cover = r.Citations[0];
        Assert.Equal(("WorkCover COC.pdf", 1, true), (cover.File, cover.Page, cover.QuoteVerified));
        var smp = r.Citations[1];
        Assert.Equal(("Safety Management Plan 2024.docx", (int?)null, "Safety Management Plan > 2 Scope", true, false),
            (smp.File, smp.Page, smp.Section, smp.Superseded, smp.QuoteVerified));
        Assert.Equal([1, 2], r.Retrieved.Select(p => p.Number));
        Assert.Equal((900, 230), (r.Usage.InputTokens, r.Usage.OutputTokens));
    }

    [Fact]
    public async Task NotFoundHasTheFixedAnswerAndNoCitations()
    {
        using var chat = new FakeChat("""{"found": false, "answer": "I couldn't find it", "citations": [{"passage": 1, "quote": "x"}]}""");

        var r = await Service(new FakeSearch(Pack.WorkCover), chat).AskAsync("What is the CEO's shoe size?");

        Assert.False(r.Found);
        Assert.Equal(AskPrompt.NotFound, r.Answer);
        Assert.Empty(r.Citations);
    }

    [Fact]
    public async Task NoPassagesMeansNotFoundWithoutCallingTheModel()
    {
        using var chat = new FakeChat("unused");

        var r = await Service(new FakeSearch(), chat).AskAsync("Anything?");

        Assert.False(r.Found);
        Assert.Empty(chat.Messages);
    }

    [Fact]
    public async Task PromptCarriesTheCheckDatePassageHeadersAndAStrictSchema()
    {
        using var chat = new FakeChat("""{"found": false, "answer": "", "citations": []}""");

        await Service(new FakeSearch(Pack.WorkCover, Pack.SmpRevA, Pack.Matrix), chat).AskAsync("Who holds a forklift licence?");

        var system = chat.Messages[0].Text;
        var user = chat.Messages[1].Text;
        Assert.Contains("1 February 2027", system, StringComparison.Ordinal);
        Assert.Contains("[1] WorkCover COC.pdf | SAMPLE-WC-0012345 | Page 1 | Section: Certificate of Currency", user, StringComparison.Ordinal);
        Assert.Contains("[2] Safety Management Plan 2024.docx | IVH-HSE-PLN-001 Rev A | Section: Safety Management Plan > 2 Scope | SUPERSEDED",
            user, StringComparison.Ordinal);
        Assert.Contains("[3] Training Matrix 2026 (current).xlsx | IVH-HSE-REG-001 Rev F | Sheet: Matrix | Section: Matrix", user,
            StringComparison.Ordinal);
        Assert.IsType<ChatResponseFormatJson>(chat.Options?.ResponseFormat);
        Assert.Equal(true, chat.Options?.AdditionalProperties?["strict"]);
    }

    [Fact]
    public async Task AReplyThatIsntJsonIsAnError()
    {
        using var chat = new FakeChat("Sure! The answer is 30 June.");

        await Assert.ThrowsAsync<ModelReplyException>(() => Service(new FakeSearch(Pack.WorkCover), chat).AskAsync("q"));
    }

    [Fact]
    public void QuotesMatchIgnoringWhitespaceCaseAndDashes()
    {
        Assert.Equal(AskService.Flat("1 July 2026 – 30 June"), AskService.Flat("1 july 2026 -\n30 JUNE"));
    }
}

public class StrictSchemaOnTheWireTests
{
    /// <summary>Captures the request the OpenAI SDK sends, and answers with a minimal chat completion.</summary>
    private sealed class CaptureHandler : HttpMessageHandler
    {
        public string? Body { get; private set; }

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            Body = await request.Content!.ReadAsStringAsync(cancellationToken);
            const string completion = """
                {"id":"x","object":"chat.completion","created":0,"model":"fake","choices":[{"index":0,
                 "message":{"role":"assistant","content":"{\"found\":false,\"answer\":\"\",\"citations\":[]}"},"finish_reason":"stop"}],
                 "usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}}
                """;
            return new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(completion, Encoding.UTF8, "application/json") };
        }
    }

    [Fact]
    public async Task TheRequestAsksForAStrictJsonSchema()
    {
        using var handler = new CaptureHandler();
        using var http = new HttpClient(handler);
        var openAi = new OpenAIClient(new ApiKeyCredential("test"), new OpenAIClientOptions
        {
            Endpoint = new Uri("https://example.test/openai/v1/"),
            Transport = new HttpClientPipelineTransport(http),
        });
        using var chat = openAi.GetChatClient("grok-4.7").AsIChatClient();

        await new AskService(new FakeSearch(Pack.WorkCover), chat, new AskOptions(8, Pack.CheckDate)).AskAsync("q");

        using var body = JsonDocument.Parse(handler.Body!);
        var format = body.RootElement.GetProperty("response_format");
        Assert.Equal("json_schema", format.GetProperty("type").GetString());
        Assert.True(format.GetProperty("json_schema").GetProperty("strict").GetBoolean());
    }
}

public class AskEndpointTests(WebApplicationFactory<Program> factory) : IClassFixture<WebApplicationFactory<Program>>
{
    private HttpClient Client(string reply) => factory.WithWebHostBuilder(b => b.WithSignInOff().ConfigureTestServices(services =>
    {
        // Set everything the endpoint uses, so the test doesn't depend on a local .env (CI has none).
        services.AddSingleton(new AskOptions(8, Pack.CheckDate));
        services.AddSingleton<IPackSearch>(new FakeSearch(Pack.WorkCover));
        services.AddSingleton<IChatClient>(new FakeChat(reply));
    })).CreateClient();

    [Fact]
    public async Task ReturnsTheAnswerWithCitations()
    {
        using var client = Client("""{"found": true, "answer": "30 June 2027.", "citations": [{"passage": 1, "quote": "30 June 2027"}]}""");

        using var response = await client.PostAsJsonAsync("/ask", new { question = "When does WorkCover expire?" });

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        using var json = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        Assert.Equal("30 June 2027.", json.RootElement.GetProperty("answer").GetString());
        var citation = json.RootElement.GetProperty("citations")[0];
        Assert.Equal("WorkCover COC.pdf", citation.GetProperty("file").GetString());
        Assert.Equal(1, citation.GetProperty("page").GetInt32());
        Assert.Equal("2027-02-01", json.RootElement.GetProperty("checkDate").GetString());
    }

    [Theory]
    [InlineData("")]
    [InlineData("   ")]
    public async Task AnEmptyQuestionIsABadRequest(string question)
    {
        using var client = Client("unused");

        using var response = await client.PostAsJsonAsync("/ask", new { question });

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task AnUnusableModelReplyIsABadGateway()
    {
        using var client = Client("not json");

        using var response = await client.PostAsJsonAsync("/ask", new { question = "q" });

        Assert.Equal(HttpStatusCode.BadGateway, response.StatusCode);
    }
}
