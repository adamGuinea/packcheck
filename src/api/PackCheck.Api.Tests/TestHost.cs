using Microsoft.AspNetCore.Hosting;

namespace PackCheck.Api.Tests;

internal static class TestHost
{
    /// <summary>
    /// Endpoint tests run with sign-in off, whatever the local .env says. The .env loader only fills settings that are
    /// empty, so a placeholder ("&lt;…&gt;" counts as not set, AUTH-2) keeps a real registration in .env out of the test.
    /// AuthTests sets real values instead.
    /// </summary>
    public static IWebHostBuilder WithSignInOff(this IWebHostBuilder builder) => builder
        .UseSetting("ENTRA_TENANT_ID", "<off in tests>")
        .UseSetting("ENTRA_API_CLIENT_ID", "<off in tests>");
}
