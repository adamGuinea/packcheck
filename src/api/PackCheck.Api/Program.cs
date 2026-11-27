using PackCheck.Api;
using PackCheck.Api.Ask;
using PackCheck.Api.Auth;
using PackCheck.Api.Documents;
using PackCheck.Api.Expiries;
using PackCheck.Api.Gaps;
using PackCheck.Api.Models;

var builder = WebApplication.CreateBuilder(args);

if (builder.Environment.IsDevelopment())
{
    builder.Configuration.AddDotEnv(builder.Environment.ContentRootPath);
}

builder.Services.AddOpenApi();
builder.Services.AddHealthChecks();
builder.Services.AddPackCheckAuth(builder.Configuration, builder.Environment);
builder.Services.AddPackCheckModels(builder.Configuration);
builder.Services.AddPackCheckAsk(builder.Configuration);
builder.Services.AddPackCheckGaps(builder.Configuration, builder.Environment.ContentRootPath);
builder.Services.AddPackCheckExpiries(builder.Configuration, builder.Environment.ContentRootPath);
builder.Services.AddPackCheckDocuments(builder.Configuration, builder.Environment.ContentRootPath);

var app = builder.Build();

if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

// No HTTPS redirection: in Azure, TLS ends at the platform's ingress (#30).

app.UseAuthentication();
app.UseAuthorization();

// Liveness check for local runs, CI and the Azure platform. Open: no sign-in needed.
app.MapHealthChecks("/health");

// Questions about the pack, with citations (#14).
app.MapAsk();

// The pack checked against a principal document's extracted requirements (#18).
app.MapGaps();

// Every expiry and due date in the pack, at the check date (#19).
app.MapExpiries();

// The pack's files, so a citation can open its document at the cited page (#22).
app.MapDocuments();

// Requirement extraction (#16) and building the expiry register (#19) are Python steps (REQ-1, EXP-1).

app.Run();

// Lets the test project start the app in memory with WebApplicationFactory.
public partial class Program;
