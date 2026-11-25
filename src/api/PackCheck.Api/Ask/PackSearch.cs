using Azure.Core;
using Azure.Search.Documents;
using Azure.Search.Documents.Models;
using Microsoft.Extensions.AI;

namespace PackCheck.Api.Ask;

/// <summary>One retrieved chunk of the pack, with what's needed to cite it.</summary>
public sealed record Passage(
    string Id,
    string File,
    string? DocumentNumber,
    string? Title,
    string? Revision,
    bool Superseded,
    int? Page,
    string? Sheet,
    string? Section,
    string Content,
    double Score);

/// <summary>Finds the chunks most likely to answer a question.</summary>
public interface IPackSearch
{
    Task<IReadOnlyList<Passage>> SearchAsync(string question, int top, CancellationToken cancellationToken = default);
}

/// <summary>
/// Hybrid search on the AI Search index, the same query as ingestion/search.py (ING-18): BM25 over the text plus
/// the question's embedding against content_vector, merged by reciprocal rank fusion, 50 candidates a side.
/// The question is embedded with the same deployment the chunks were (AZURE_OPENAI_EMBEDDING_DEPLOYMENT).
/// </summary>
public sealed class AzurePackSearch(SearchClient client, IEmbeddingGenerator<string, Embedding<float>> embedder) : IPackSearch
{
    public const string VectorField = "content_vector";
    public const int HybridCandidates = 50;

    private static readonly string[] Fields =
        ["id", "file", "document_number", "title", "revision", "superseded", "page", "sheet", "section", "content"];

    public async Task<IReadOnlyList<Passage>> SearchAsync(string question, int top, CancellationToken cancellationToken = default)
    {
        var embeddings = await embedder.GenerateAsync([question], cancellationToken: cancellationToken).ConfigureAwait(false);
        var options = new SearchOptions
        {
            Size = top,
            SearchMode = SearchMode.Any,
            QueryType = SearchQueryType.Simple,
            VectorSearch = new VectorSearchOptions
            {
                Queries =
                {
                    new VectorizedQuery(embeddings[0].Vector)
                    {
                        KNearestNeighborsCount = Math.Max(top, HybridCandidates),
                        Fields = { VectorField },
                    },
                },
            },
        };
        foreach (var field in Fields)
        {
            options.Select.Add(field);
        }

        var response = await client.SearchAsync<SearchDocument>(question, options, cancellationToken).ConfigureAwait(false);
        var passages = new List<Passage>();
        await foreach (var result in response.Value.GetResultsAsync().ConfigureAwait(false))
        {
            passages.Add(ToPassage(result.Document, result.Score ?? 0));
        }

        return passages;
    }

    public static Passage ToPassage(SearchDocument d, double score)
    {
        ArgumentNullException.ThrowIfNull(d);
        return new Passage(
            Id: d.GetString("id"),
            File: d.GetString("file"),
            DocumentNumber: d.GetString("document_number"),
            Title: d.GetString("title"),
            Revision: d.GetString("revision"),
            Superseded: d.TryGetValue("superseded", out var s) && s is true,
            Page: d.TryGetValue("page", out var p) && p is not null ? Convert.ToInt32(p, System.Globalization.CultureInfo.InvariantCulture) : null,
            Sheet: d.GetString("sheet"),
            Section: d.GetString("section"),
            Content: d.GetString("content") ?? "",
            Score: score);
    }
}

/// <summary>The index to search: AZURE_SEARCH_ENDPOINT and AZURE_SEARCH_INDEX, the same settings as Python.</summary>
public sealed record SearchSettings(Uri Endpoint, string Index)
{
    public static SearchSettings FromConfiguration(IConfiguration configuration)
    {
        ArgumentNullException.ThrowIfNull(configuration);
        var endpoint = configuration["AZURE_SEARCH_ENDPOINT"];
        var index = configuration["AZURE_SEARCH_INDEX"];
        if (!Uri.TryCreate(endpoint, UriKind.Absolute, out var uri) || endpoint.Contains('<', StringComparison.Ordinal))
        {
            throw new InvalidOperationException("Set AZURE_SEARCH_ENDPOINT (in .env locally; see .env.example).");
        }

        if (string.IsNullOrWhiteSpace(index))
        {
            throw new InvalidOperationException("Set AZURE_SEARCH_INDEX (in .env locally; see .env.example).");
        }

        return new SearchSettings(uri, index.Trim());
    }

    public SearchClient CreateClient(TokenCredential credential) => new(Endpoint, Index, credential);
}
