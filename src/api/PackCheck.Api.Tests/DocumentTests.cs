using System.Net;
using System.Net.Http.Json;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.DependencyInjection;
using PackCheck.Api.Documents;

namespace PackCheck.Api.Tests;

public sealed class DocumentTests : IClassFixture<WebApplicationFactory<Program>>, IDisposable
{
    private readonly WebApplicationFactory<Program> _factory;
    private readonly DirectoryInfo _pack = Directory.CreateTempSubdirectory("packcheck-pack-");
    private readonly DirectoryInfo _outside;

    public DocumentTests(WebApplicationFactory<Program> factory)
    {
        _factory = factory;
        File.WriteAllText(Path.Combine(_pack.FullName, "COC Public Liability 26-27.pdf"), "%PDF-1.7 test");
        File.WriteAllText(Path.Combine(_pack.FullName, "Chem register + SDS list.xlsx"), "xlsx");
        File.WriteAllText(Path.Combine(_pack.FullName, "README.md"), "not a document");
        File.WriteAllText(Path.Combine(_pack.FullName, ".DS_Store"), "hidden");
        _outside = _pack.Parent!.CreateSubdirectory($"{_pack.Name}-outside");
        File.WriteAllText(Path.Combine(_outside.FullName, "secret.txt"), "outside the pack");
    }

    public void Dispose()
    {
        _pack.Delete(recursive: true);
        _outside.Delete(recursive: true);
    }

    private HttpClient Client() => _factory.WithWebHostBuilder(b => b.WithSignInOff().ConfigureTestServices(services =>
        services.AddSingleton(new DocumentOptions(_pack.FullName)))).CreateClient();

    [Fact]
    public async Task ListsOnlyPackDocuments()
    {
        using var client = Client();
        var names = await client.GetFromJsonAsync<string[]>("/documents");
        Assert.Equal(["COC Public Liability 26-27.pdf", "Chem register + SDS list.xlsx"], names!);
    }

    [Fact]
    public async Task ServesADocumentByNameWithItsTypeAndName()
    {
        using var client = Client();
        using var response = await client.GetAsync(new Uri("/documents/" + Uri.EscapeDataString("COC Public Liability 26-27.pdf"), UriKind.Relative));

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal("application/pdf", response.Content.Headers.ContentType?.MediaType);
        Assert.Equal("COC Public Liability 26-27.pdf", response.Content.Headers.ContentDisposition?.FileNameStar);
        Assert.Equal("%PDF-1.7 test", await response.Content.ReadAsStringAsync());
    }

    [Fact]
    public async Task NamesWithPlusesAndSpacesWork()
    {
        using var client = Client();
        using var response = await client.GetAsync(new Uri("/documents/" + Uri.EscapeDataString("Chem register + SDS list.xlsx"), UriKind.Relative));
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }

    [Theory]
    [InlineData("README.md")]
    [InlineData(".DS_Store")]
    [InlineData("coc public liability 26-27.pdf")]
    [InlineData("..%2F{outside}%2Fsecret.txt")]
    [InlineData("nothing.pdf")]
    public async Task AnythingElseIsNotFound(string name)
    {
        using var client = Client();
        var path = "/documents/" + name.Replace("{outside}", _outside.Name, StringComparison.Ordinal);
        using var response = await client.GetAsync(new Uri(path, UriKind.Relative));
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }
}
