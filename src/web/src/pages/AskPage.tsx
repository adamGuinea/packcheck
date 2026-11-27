import { type FormEvent, useState } from "react";
import { ApiError, apiFetch } from "../api";
import { DocumentViewer, type ViewerTarget } from "../viewer/DocumentViewer";

/** One citation in an /ask answer (src/api/README.md, POST /ask). */
export interface Citation {
  file: string;
  documentNumber: string | null;
  title: string | null;
  revision: string | null;
  superseded: boolean;
  page: number | null;
  sheet: string | null;
  section: string | null;
  quote: string;
  quoteVerified: boolean;
}

export interface AskResponse {
  question: string;
  found: boolean;
  answer: string;
  citations: Citation[];
  checkDate: string;
}

const MAX_LENGTH = 1000; // the API's limit (AskEndpoints.MaxQuestionLength)

const EXAMPLES = [
  "Is our public liability insurance current?",
  "Who holds a current first aid certificate on the Ironbark Creek crew?",
  "What does the isolation procedure say about applying personal locks?",
];

/** Where in the document a citation points: a page for PDFs and images, otherwise a sheet or section (ASK-5). */
export function citationPlace(c: Citation): string {
  if (c.page != null) return `p. ${c.page}`;
  if (c.sheet) return `sheet ${c.sheet}`;
  if (c.section) return c.section.split(" > ").at(-1) ?? c.section;
  return "";
}

/** Citations to the same place in the same document, shown as one chip (the model often quotes one page several times). */
export interface CitationGroup {
  key: string;
  first: Citation;
  citations: Citation[];
}

export function groupCitations(citations: Citation[]): CitationGroup[] {
  const groups = new Map<string, CitationGroup>();
  for (const c of citations) {
    const key = `${c.file}|${citationPlace(c)}`;
    const group = groups.get(key);
    if (group) group.citations.push(c);
    else groups.set(key, { key, first: c, citations: [c] });
  }
  return [...groups.values()];
}

export function AskPage() {
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState<string | null>(null);
  const [result, setResult] = useState<AskResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [viewing, setViewing] = useState<ViewerTarget | null>(null);

  async function ask(text: string) {
    const q = text.trim();
    if (!q || busy) return;
    setBusy(true);
    setAsked(q);
    setResult(null);
    setError(null);
    try {
      setResult(await apiFetch<AskResponse>("/ask", { method: "POST", body: JSON.stringify({ question: q }) }));
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 502
          ? "The model's reply couldn't be used. Try asking again."
          : e instanceof Error
            ? e.message
            : String(e),
      );
    } finally {
      setBusy(false);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void ask(question);
  }

  return (
    <section className="panel ask">
      <h1>Ask</h1>
      <p className="muted">Ask about the supplier's pack. Answers come only from its documents, with a citation for each fact.</p>

      <form onSubmit={submit}>
        <label htmlFor="question" className="sr-only">
          Question
        </label>
        <textarea
          id="question"
          rows={2}
          maxLength={MAX_LENGTH}
          placeholder="e.g. Is our public liability insurance current?"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void ask(question);
            }
          }}
        />
        <div className="ask-actions">
          <button type="submit" disabled={busy || !question.trim()}>
            {busy ? "Asking…" : "Ask"}
          </button>
          <span className="muted small">
            {question.length}/{MAX_LENGTH}
          </span>
        </div>
      </form>

      {!asked && (
        <div className="examples">
          <span className="muted small">Try:</span>
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              type="button"
              className="link"
              onClick={() => {
                setQuestion(ex);
                void ask(ex);
              }}
            >
              {ex}
            </button>
          ))}
        </div>
      )}

      {busy && (
        <p className="muted" role="status">
          Searching the pack and reading the passages… this usually takes 5 to 15 seconds.
        </p>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {result && <Answer result={result} onOpen={setViewing} />}
      {viewing && <DocumentViewer target={viewing} onClose={() => setViewing(null)} />}
    </section>
  );
}

/** What the viewer needs to open a group of citations: the document, the place, and every quote from it there. */
export function viewerTarget(group: CitationGroup): ViewerTarget {
  const c = group.first;
  return { file: c.file, page: c.page, sheet: c.sheet, section: c.section, quotes: group.citations.map((x) => x.quote) };
}

function Answer({ result, onOpen }: { result: AskResponse; onOpen: (t: ViewerTarget) => void }) {
  if (!result.found) {
    return (
      <div className="answer not-found" role="status">
        <strong>{result.answer}</strong>
        <p className="muted small">
          None of the passages search found answers this. The pack may not hold it, or it may be worded differently: try
          naming the document or the person.
        </p>
      </div>
    );
  }
  return (
    <div className="answer">
      <p className="answer-text">{result.answer}</p>
      {result.citations.length > 0 && (
        <ul className="citations" aria-label="Citations">
          {groupCitations(result.citations).map((g) => (
            <CitationChip key={g.key} group={g} onOpen={() => onOpen(viewerTarget(g))} />
          ))}
        </ul>
      )}
      <p className="muted small">
        As at the check date,{" "}
        {new Date(result.checkDate).toLocaleDateString("en-AU", { day: "numeric", month: "long", year: "numeric" })}.
      </p>
    </div>
  );
}

function CitationChip({ group, onOpen }: { group: CitationGroup; onOpen: () => void }) {
  const [open, setOpen] = useState(false);
  const c = group.first;
  const place = citationPlace(c);
  const unverified = group.citations.some((x) => !x.quoteVerified);
  return (
    <li>
      <button
        type="button"
        className={`chip${c.superseded ? " superseded" : ""}`}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {c.file}
        {place && <span className="chip-place"> · {place}</span>}
        {group.citations.length > 1 && <span className="chip-tag">{group.citations.length} quotes</span>}
        {c.superseded && <span className="chip-tag">superseded</span>}
        {unverified && <span className="chip-tag warn">quote not found</span>}
      </button>
      {open && (
        <div className="quote">
          {group.citations.map((x, i) => (
            <blockquote key={i} className={x.quoteVerified ? undefined : "unverified"}>
              “{x.quote}”
            </blockquote>
          ))}
          <p className="muted small">
            {[c.documentNumber && `${c.documentNumber}${c.revision ? ` Rev ${c.revision}` : ""}`, c.title, c.section]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {unverified && (
            <p className="error small">A quote marked in red wasn't found in the passage word for word: check the document.</p>
          )}
          <button type="button" className="link" onClick={onOpen}>
            Open the document{c.page != null ? ` at page ${c.page}` : ""}
          </button>
        </div>
      )}
    </li>
  );
}
