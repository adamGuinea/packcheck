using Microsoft.AspNetCore.Authentication.JwtBearer;

namespace PackCheck.Api.Auth;

/// <summary>
/// The API's Entra ID app registration (#20): its tenant and client ID, and the scope a caller's token must carry.
/// From ENTRA_TENANT_ID and ENTRA_API_CLIENT_ID (in .env locally).
/// </summary>
public sealed record EntraAuthOptions(string TenantId, string ApiClientId)
{
    /// <summary>The delegated scope the API exposes; the web app asks for api://&lt;client id&gt;/access_as_user.</summary>
    public const string Scope = "access_as_user";

    public string Authority => $"https://login.microsoftonline.com/{TenantId}/v2.0";

    public static EntraAuthOptions? FromConfiguration(IConfiguration configuration)
    {
        ArgumentNullException.ThrowIfNull(configuration);
        var tenant = configuration["ENTRA_TENANT_ID"];
        var client = configuration["ENTRA_API_CLIENT_ID"];
        static bool Set(string? v) => !string.IsNullOrWhiteSpace(v) && !v.Contains('<', StringComparison.Ordinal);
        return Set(tenant) && Set(client) ? new EntraAuthOptions(tenant!.Trim(), client!.Trim()) : null;
    }
}

public static class AuthSetup
{
    /// <summary>The policy every endpoint except /health uses.</summary>
    public const string Policy = "PackCheckUser";

    /// <summary>
    /// With an Entra registration configured, endpoints need a bearer token from that tenant, for this API, carrying the
    /// access_as_user scope (AUTH-1). Without one, the API runs open, and only in Development; anywhere else it
    /// refuses to start, so a deployed API can't end up open by a missing setting (AUTH-2).
    /// </summary>
    public static IServiceCollection AddPackCheckAuth(this IServiceCollection services, IConfiguration configuration,
        IHostEnvironment environment)
    {
        ArgumentNullException.ThrowIfNull(environment);
        var entra = EntraAuthOptions.FromConfiguration(configuration);
        if (entra is null)
        {
            if (!environment.IsDevelopment())
            {
                throw new InvalidOperationException(
                    "Set ENTRA_TENANT_ID and ENTRA_API_CLIENT_ID: outside Development the API always requires sign-in.");
            }

            services.AddAuthentication(); // no schemes: UseAuthentication still needs its services
            services.AddAuthorizationBuilder().AddPolicy(Policy, p => p.RequireAssertion(_ => true));
            return services;
        }

        services.AddSingleton(entra);
        services.AddAuthentication(JwtBearerDefaults.AuthenticationScheme).AddJwtBearer(o =>
        {
            o.Authority = entra.Authority;
            o.MapInboundClaims = false;
            o.TokenValidationParameters.ValidAudiences = [entra.ApiClientId, $"api://{entra.ApiClientId}"];
            o.TokenValidationParameters.ValidIssuers =
                [entra.Authority, $"https://sts.windows.net/{entra.TenantId}/"];
        });
        services.AddAuthorizationBuilder().AddPolicy(Policy, p => p
            .AddAuthenticationSchemes(JwtBearerDefaults.AuthenticationScheme)
            .RequireAuthenticatedUser()
            .RequireAssertion(c => c.User.FindAll("scp")
                .SelectMany(s => s.Value.Split(' ', StringSplitOptions.RemoveEmptyEntries))
                .Contains(EntraAuthOptions.Scope, StringComparer.Ordinal)));
        return services;
    }
}
