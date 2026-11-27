using Microsoft.AspNetCore.StaticFiles;

namespace PackCheck.Api.Documents;

/// <summary>Where the pack's files are: data/synthetic locally (DOC-1); blob storage once deployed (#30).</summary>
public sealed record DocumentOptions(string PackDirectory)
{
    /// <summary>Files in the pack folder that aren't pack documents.</summary>
    public static readonly string[] NotDocuments = ["README.md"];

    public static DocumentOptions FromConfiguration(IConfiguration configuration, string contentRoot)
    {
        ArgumentNullException.ThrowIfNull(configuration);
        var dir = configuration["PACKCHECK_PACK_DIR"];
        if (string.IsNullOrWhiteSpace(dir))
        {
            var root = DotEnv.Find(contentRoot)?.DirectoryName ?? contentRoot;
            dir = Path.Combine(root, "data", "synthetic");
        }

        return new DocumentOptions(dir);
    }
}

/// <summary>
/// The pack's documents, by file name. Only names that are in the pack folder are served: the name is looked up in the
/// folder's listing, never joined onto a path, so "../" and the like can't reach anything else (DOC-2).
/// </summary>
public sealed class DocumentStore(DocumentOptions options)
{
    private static readonly FileExtensionContentTypeProvider ContentTypes = new();

    public IReadOnlyList<string> Names()
    {
        if (!Directory.Exists(options.PackDirectory))
        {
            return [];
        }

        return Directory.EnumerateFiles(options.PackDirectory)
            .Select(Path.GetFileName)
            .OfType<string>()
            .Where(n => !n.StartsWith('.') && !DocumentOptions.NotDocuments.Contains(n, StringComparer.OrdinalIgnoreCase))
            .Order(StringComparer.Ordinal)
            .ToList();
    }

    /// <summary>The file's full path and content type, or null if no pack document has exactly that name.</summary>
    public (string Path, string ContentType)? Find(string name)
    {
        var match = Names().FirstOrDefault(n => string.Equals(n, name, StringComparison.Ordinal));
        if (match is null)
        {
            return null;
        }

        var type = ContentTypes.TryGetContentType(match, out var t) ? t : "application/octet-stream";
        return (Path.Combine(options.PackDirectory, match), type);
    }
}

public static class DocumentEndpoints
{
    public static IServiceCollection AddPackCheckDocuments(this IServiceCollection services, IConfiguration configuration, string contentRoot)
    {
        services.AddSingleton(_ => DocumentOptions.FromConfiguration(configuration, contentRoot));
        services.AddSingleton<DocumentStore>();
        return services;
    }

    public static IEndpointRouteBuilder MapDocuments(this IEndpointRouteBuilder app)
    {
        app.MapGet("/documents", (DocumentStore store) => Results.Ok(store.Names()))
            .RequireAuthorization(Auth.AuthSetup.Policy)
            .WithName("Documents")
            .WithSummary("The pack's document file names");

        app.MapGet("/documents/{name}", (string name, DocumentStore store) =>
            {
                var found = store.Find(name);
                if (found is not { } f)
                {
                    return Results.Problem($"No document called '{name}' in the pack.", statusCode: StatusCodes.Status404NotFound,
                        title: "Unknown document");
                }

                // Sent as an attachment with its name: the web app fetches it with the token and shows it itself,
                // and a saved copy keeps its name (DOC-3).
                return Results.File(f.Path, f.ContentType, fileDownloadName: name, enableRangeProcessing: true);
            })
            .RequireAuthorization(Auth.AuthSetup.Policy)
            .WithName("Document")
            .WithSummary("One pack document, by its file name, for viewing or download");
        return app;
    }
}
