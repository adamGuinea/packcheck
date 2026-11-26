using PackCheck.Api;
using PackCheck.Api.Ask;
using PackCheck.Api.Gaps;
using PackCheck.Api.Models;

var builder = WebApplication.CreateBuilder(args);

if (builder.Environment.IsDevelopment())
{
    builder.Configuration.AddDotEnv(builder.Environment.ContentRootPath);
}

builder.Services.AddOpenApi();
builder.Services.AddHealthChecks();
builder.Services.AddPackCheckModels(builder.Configuration);
builder.Services.AddPackCheckAsk(builder.Configuration);
builder.Services.AddPackCheckGaps(builder.Configuration, builder.Environment.ContentRootPath);

var app = builder.Build();

if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

// No HTTPS redirection: in Azure, TLS ends at the platform's ingress (#30).

// Liveness check for local runs, CI and the Azure platform.
app.MapHealthChecks("/health");

// Questions about the pack, with citations (#14).
app.MapAsk();

// The pack checked against a principal document's extracted requirements (#18).
app.MapGaps();

// Still to come: the expiry register (#19). Requirement extraction (#16) is a Python step (REQ-1).

app.Run();

// Lets the test project start the app in memory with WebApplicationFactory.
public partial class Program;
