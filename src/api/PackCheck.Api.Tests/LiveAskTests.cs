using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.AspNetCore.Mvc.Testing;

namespace PackCheck.Api.Tests;

/// <summary>/ask against the real index and models (PACKCHECK_LIVE_MODELS=1). The app runs in Development, so it reads .env.</summary>
public class LiveAskTests(WebApplicationFactory<Program> factory) : IClassFixture<WebApplicationFactory<Program>>
{
    [LiveFact]
    public async Task AnswersAQuestionWithAVerifiedCitation()
    {
        using var client = factory.CreateClient();

        using var response = await client.PostAsJsonAsync("/ask", new { question = "What is our WorkCover policy number?" });

        response.EnsureSuccessStatusCode();
        using var json = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        Assert.True(json.RootElement.GetProperty("found").GetBoolean());
        Assert.Contains("SAMPLE-WC-0012345", json.RootElement.GetProperty("answer").GetString(), StringComparison.Ordinal);
        var citation = json.RootElement.GetProperty("citations")[0];
        Assert.StartsWith("WorkCover COC", citation.GetProperty("file").GetString(), StringComparison.Ordinal);
        Assert.True(citation.GetProperty("quoteVerified").GetBoolean());
    }

    [LiveFact]
    public async Task DeclinesAQuestionThePackCantAnswer()
    {
        using var client = factory.CreateClient();

        using var response = await client.PostAsJsonAsync("/ask", new { question = "Do we have an asbestos management plan?" });

        response.EnsureSuccessStatusCode();
        using var json = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        Assert.False(json.RootElement.GetProperty("found").GetBoolean());
        Assert.Equal("Not found in this pack.", json.RootElement.GetProperty("answer").GetString());
    }
}
