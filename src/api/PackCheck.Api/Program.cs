using PackCheck.Api;
using PackCheck.Api.Models;

var builder = WebApplication.CreateBuilder(args);

if (builder.Environment.IsDevelopment())
{
    builder.Configuration.AddDotEnv(builder.Environment.ContentRootPath);
}

builder.Services.AddOpenApi();
builder.Services.AddHealthChecks();
builder.Services.AddPackCheckModels(builder.Configuration);

var app = builder.Build();

if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

// No HTTPS redirection: in Azure, TLS ends at the platform's ingress (#30).

// Liveness check for local runs, CI and the Azure platform.
app.MapHealthChecks("/health");

// Endpoints arrive with their issues: POST /ask (#14), requirement extraction
// (#16), gap check (#18) and expiry register (#19).

app.Run();

// Lets the test project start the app in memory with WebApplicationFactory.
public partial class Program;
