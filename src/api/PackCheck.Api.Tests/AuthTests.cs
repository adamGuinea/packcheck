using System.Net;
using System.Net.Http.Headers;
using System.Security.Claims;
using System.Text;
using Microsoft.AspNetCore.Authentication.JwtBearer;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Protocols.OpenIdConnect;
using Microsoft.IdentityModel.Tokens;
using PackCheck.Api.Auth;
using PackCheck.Api.Expiries;

namespace PackCheck.Api.Tests;

/// <summary>The API with an Entra registration configured: tokens are checked, signed here with a test key.</summary>
public class AuthTests(WebApplicationFactory<Program> factory) : IClassFixture<WebApplicationFactory<Program>>
{
    private const string Tenant = "11111111-1111-1111-1111-111111111111";
    private const string ApiClient = "22222222-2222-2222-2222-222222222222";
    private static readonly SymmetricSecurityKey Key = new(Encoding.UTF8.GetBytes("a test signing key that is long enough for HS256"));

    private HttpClient Client() => factory.WithWebHostBuilder(b =>
    {
        b.UseSetting("ENTRA_TENANT_ID", Tenant);
        b.UseSetting("ENTRA_API_CLIENT_ID", ApiClient);
        b.ConfigureTestServices(services =>
        {
            services.AddSingleton(new ExpiryOptions("/nowhere", ExpiryOptions.Days, Pack.CheckDate));
            services.AddSingleton<IExpiryStore>(new FakeExpiryStore(ExpiryServiceTests.Item("First aid", "2026-11-12")));
            // Check tokens against the test key instead of fetching Entra's signing keys.
            services.PostConfigure<JwtBearerOptions>(JwtBearerDefaults.AuthenticationScheme, o =>
            {
                o.Configuration = new OpenIdConnectConfiguration();
                o.TokenValidationParameters.IssuerSigningKey = Key;
            });
        });
    }).CreateClient();

    private static string Token(string scope = EntraAuthOptions.Scope, string audience = ApiClient, int minutes = 30) =>
        new JsonWebTokenHandler().CreateToken(new SecurityTokenDescriptor
        {
            Issuer = $"https://login.microsoftonline.com/{Tenant}/v2.0",
            Audience = audience,
            Expires = DateTime.UtcNow.AddMinutes(minutes),
            NotBefore = DateTime.UtcNow.AddMinutes(minutes < 0 ? minutes - 5 : -1),
            Subject = new ClaimsIdentity([new Claim("scp", scope), new Claim("name", "Test User")]),
            SigningCredentials = new SigningCredentials(Key, SecurityAlgorithms.HmacSha256),
        });

    private static async Task<HttpStatusCode> Get(HttpClient client, string url, string? token)
    {
        using var request = new HttpRequestMessage(HttpMethod.Get, new Uri(url, UriKind.Relative));
        if (token is not null)
        {
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
        }

        using var response = await client.SendAsync(request);
        return response.StatusCode;
    }

    [Fact]
    public async Task HealthNeedsNoSignIn()
    {
        using var client = Client();
        Assert.Equal(HttpStatusCode.OK, await Get(client, "/health", null));
    }

    [Fact]
    public async Task NoTokenIsUnauthorised()
    {
        using var client = Client();
        Assert.Equal(HttpStatusCode.Unauthorized, await Get(client, "/expiries", null));
    }

    [Fact]
    public async Task AValidTokenWithTheScopeIsAccepted()
    {
        using var client = Client();
        Assert.Equal(HttpStatusCode.OK, await Get(client, "/expiries", Token()));
        Assert.Equal(HttpStatusCode.OK, await Get(client, "/expiries", Token(audience: $"api://{ApiClient}")));
    }

    [Theory]
    [InlineData("User.Read")]
    [InlineData("")]
    public async Task ATokenWithoutTheScopeIsForbidden(string scope)
    {
        using var client = Client();
        Assert.Equal(HttpStatusCode.Forbidden, await Get(client, "/expiries", Token(scope: scope)));
    }

    [Fact]
    public async Task ATokenForAnotherApiOrExpiredIsUnauthorised()
    {
        using var client = Client();
        Assert.Equal(HttpStatusCode.Unauthorized, await Get(client, "/expiries", Token(audience: "33333333-3333-3333-3333-333333333333")));
        Assert.Equal(HttpStatusCode.Unauthorized, await Get(client, "/expiries", Token(minutes: -10)));
    }
}

public class AuthOutsideDevelopmentTests
{
    [Fact]
    public void WithoutARegistrationTheApiWontStartOutsideDevelopment()
    {
        using var factory = new WebApplicationFactory<Program>().WithWebHostBuilder(b => b.UseEnvironment(Environments.Production));
        var e = Assert.ThrowsAny<Exception>(() => factory.CreateClient());
        Assert.Contains("ENTRA_TENANT_ID", e.ToString(), StringComparison.Ordinal);
    }
}
