using System.Globalization;
using System.Text;
using System.Text.Json;
using PackCheck.Api.Ask;

namespace PackCheck.Api.Gaps;

/// <summary>The instructions, the requirement with its passages, and the finding schema sent to the chat model.</summary>
public static class GapPrompt
{
    public static string System(DateOnly checkDate, string? supplier) => $"""
        You check whether a supplier's compliance document pack meets one requirement from a principal contractor's
        prequalification or HSE document. Use only the numbered passages from the pack. A reviewer will rely on your
        finding, so be strict: a requirement is met only when the passages show it.

        The supplier is {supplier ?? "the company the pack belongs to"}. The check date is
        {checkDate.ToString("d MMMM yyyy", CultureInfo.InvariantCulture)}: judge "current", "expired" and "overdue" against it.

        Decide:
        - applies: "yes" if the requirement has no condition, or the passages show the condition holds for this supplier
          (for example, it operates heavy vehicles). "no" only if the passages show the condition doesn't hold.
          "unclear" if the passages don't settle it.
        - status, whether or not it applies:
          - "Met": current passages show the requirement is met in full.
          - "Partial": some of it is shown, but something is missing or wrong: part of what's asked isn't there, a
            document is unsigned or incomplete, a record is out of date, it's in another company's name, or passages
            contradict each other or the requirement.
          - "Missing": the passages don't show it. Don't assume documents exist that these passages don't show.
          - "Expired": the evidence is a certificate, licence, ticket, inspection or calibration whose date has passed
            at the check date, and no current replacement appears. Use this rather than "Partial" when an expiry is
            what fails the requirement.
        - Check the evidence itself, not just its title: whose name it's in, whether it's signed and dated where it
          should be, whether registers and records are current, whether people assigned to the work hold what's
          needed, and whether documents agree with each other.
        - Judge what records show, not just that they exist. A requirement isn't met in full when the passages show
          entries expired for people or plant still in use, actions open past their due date, records that stop well
          before the check date, a review date that has passed, a missing sign-off, or a document the pack refers to
          that isn't in it.
        - The evidence the principal expects is a list of examples. Any one kind that shows the requirement is met is
          enough: don't mark "Partial" only because another example on the list isn't in the pack. Do mark "Partial"
          when the requirement itself asks for something the passages don't show (a record as well as a procedure).
        - A passage marked SUPERSEDED is an older revision. It doesn't show the requirement is met; judge from current
          revisions. (Search leaves superseded revisions out, so you shouldn't see any.)
        - Known problems in the pack: you may be given problems already found by a document audit and the expiry
          register (expired certificates, overdue reviews, missing sign-offs, missing documents, contradictions). If one
          is about evidence this requirement relies on, take it into account in the status and reason, and list its id
          in pack_findings. Leave out the ones that don't bear on this requirement.
        - reason: one sentence naming the document and the fact that decides the status.
        - citations: the passages your finding relies on: the passage number and a short quote copied exactly,
          character for character. For "Missing", cite only passages that show the gap (such as a register listing
          something that isn't in the pack); otherwise none.
        """;

    public static string User(Requirement requirement, string principal, IReadOnlyList<Passage> passages,
        IReadOnlyList<PackFinding>? known = null)
    {
        ArgumentNullException.ThrowIfNull(requirement);
        ArgumentNullException.ThrowIfNull(passages);
        var sb = new StringBuilder()
            .Append("Requirement ").Append(requirement.Id).Append(" from ").Append(principal)
            .Append(" (").Append(requirement.Category).AppendLine("):")
            .AppendLine(requirement.Text)
            .Append("Condition: ").AppendLine(string.IsNullOrWhiteSpace(requirement.Condition) ? "none" : requirement.Condition);
        if (requirement.Evidence is { Count: > 0 } evidence)
        {
            sb.Append("Evidence the principal expects: ").AppendLine(string.Join("; ", evidence));
        }

        sb.AppendLine().AppendLine("Passages:");
        for (var i = 0; i < passages.Count; i++)
        {
            sb.AppendLine().Append('[').Append(i + 1).Append("] ").AppendLine(AskPrompt.Header(passages[i])).AppendLine(passages[i].Content.Trim());
        }

        if (known is { Count: > 0 })
        {
            sb.AppendLine().AppendLine("Known problems in the pack:");
            foreach (var f in known)
            {
                sb.Append("- ").Append(f.Id).Append(" [").Append(f.Category).Append("] ").Append(f.File).Append(": ")
                    .AppendLine(f.Reason);
            }
        }

        return sb.ToString();
    }

    /// <summary>What's searched for: the requirement and the evidence it expects (GAP-2).</summary>
    public static string Query(Requirement requirement)
    {
        ArgumentNullException.ThrowIfNull(requirement);
        return requirement.Evidence is { Count: > 0 } evidence
            ? $"{requirement.Text} {string.Join("; ", evidence)}"
            : requirement.Text;
    }

    /// <summary>How many of the expected kinds of evidence get a search of their own (GAP-10).</summary>
    public const int EvidenceSearches = 3;

    /// <summary>The searches for a requirement: the requirement with its evidence, then each kind of evidence alone.</summary>
    public static IReadOnlyList<string> Queries(Requirement requirement)
    {
        ArgumentNullException.ThrowIfNull(requirement);
        var queries = new List<string> { Query(requirement) };
        if (requirement.Evidence is { Count: > 1 } evidence)
        {
            queries.AddRange(evidence.Where(e => !string.IsNullOrWhiteSpace(e)).Take(EvidenceSearches));
        }
        else if (requirement.Evidence is { Count: 1 } one && !string.IsNullOrWhiteSpace(one[0]))
        {
            queries.Add(one[0]);
        }

        return queries.Distinct(StringComparer.OrdinalIgnoreCase).ToList();
    }

    /// <summary>Strict JSON Schema for the finding (LLM-4).</summary>
    public static readonly JsonElement Schema = JsonElement.Parse("""
        {
          "type": "object",
          "properties": {
            "applies": { "type": "string", "enum": ["yes", "no", "unclear"] },
            "status": { "type": "string", "enum": ["Met", "Partial", "Missing", "Expired"] },
            "reason": { "type": "string", "description": "one sentence: the document and the fact that decides it" },
            "pack_findings": { "type": "array", "items": { "type": "string" }, "description": "ids of known problems that bear on it" },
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
          "required": ["applies", "status", "reason", "pack_findings", "citations"],
          "additionalProperties": false
        }
        """);
}
