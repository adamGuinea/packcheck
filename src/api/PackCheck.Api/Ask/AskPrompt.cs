using System.Globalization;
using System.Text;
using System.Text.Json;

namespace PackCheck.Api.Ask;

/// <summary>The instructions, the numbered passages and the answer schema sent to the chat model.</summary>
public static class AskPrompt
{
    public const string NotFound = "Not found in this pack.";

    public static string System(DateOnly checkDate) => $"""
        You answer questions about a supplier's compliance document pack: safety plans, procedures, SWMS, licences,
        insurance certificates, registers and training records. Use only the numbered passages you are given.

        Rules:
        - Answer only from the passages. Don't use outside knowledge, and don't guess or fill gaps.
        - If the passages don't contain the answer, set "found" to false, set "answer" to "{NotFound}", and give no citations.
        - Cite every passage your answer relies on: its number, and a short quote copied exactly, character for character,
          from that passage (the words that prove the point, not a paraphrase).
        - The check date is {checkDate.ToString("d MMMM yyyy", CultureInfo.InvariantCulture)}. Judge "current", "expired"
          and "due" against that date, not today's. Whenever a date matters, say whether it is current, expired or
          overdue at the check date.
        - A passage marked SUPERSEDED is from an older revision that a later one in the pack replaces. Answer from the
          current revision unless the question asks about the older one.
        - Be concise but complete: include every fact the question needs (each limit, name, owner, number and date),
          exactly as the passages write them. Usually one to four sentences.
        """;

    public static string User(string question, IReadOnlyList<Passage> passages)
    {
        ArgumentNullException.ThrowIfNull(passages);
        var sb = new StringBuilder().Append("Question: ").AppendLine(question).AppendLine().AppendLine("Passages:");
        for (var i = 0; i < passages.Count; i++)
        {
            sb.AppendLine().Append('[').Append(i + 1).Append("] ").AppendLine(Header(passages[i])).AppendLine(passages[i].Content.Trim());
        }

        return sb.ToString();
    }

    /// <summary>e.g. "Isolation Procedure RevC.docx | IVH-HSE-PRO-002 Rev C | Section: 5 Isolation steps".</summary>
    public static string Header(Passage p)
    {
        ArgumentNullException.ThrowIfNull(p);
        var parts = new List<string> { p.File };
        var doc = string.Join(' ', new[] { p.DocumentNumber, p.Revision is null ? null : $"Rev {p.Revision}" }.Where(x => x is not null));
        if (doc.Length > 0)
        {
            parts.Add(doc);
        }

        if (AskService.PageFor(p) is { } page)
        {
            parts.Add($"Page {page}");
        }

        if (p.Sheet is not null)
        {
            parts.Add($"Sheet: {p.Sheet}");
        }

        if (p.Section is not null)
        {
            parts.Add($"Section: {p.Section}");
        }

        if (p.Superseded)
        {
            parts.Add("SUPERSEDED");
        }

        return string.Join(" | ", parts);
    }

    /// <summary>Strict JSON Schema for the reply, so every answer has the same shape (LLM-4).</summary>
    public static readonly JsonElement Schema = JsonElement.Parse("""
        {
          "type": "object",
          "properties": {
            "found": { "type": "boolean", "description": "false when the passages don't answer the question" },
            "answer": { "type": "string" },
            "citations": {
              "type": "array",
              "items": {
                "type": "object",
                "properties": {
                  "passage": { "type": "integer", "description": "the passage number" },
                  "quote": { "type": "string", "description": "exact words copied from that passage" }
                },
                "required": ["passage", "quote"],
                "additionalProperties": false
              }
            }
          },
          "required": ["found", "answer", "citations"],
          "additionalProperties": false
        }
        """);
}
