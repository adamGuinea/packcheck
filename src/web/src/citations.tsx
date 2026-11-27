import { useState } from "react";
import type { ViewerTarget } from "./viewer/DocumentViewer";

/** One citation, as /ask and /gaps return it (src/api/README.md). */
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

/** What the viewer needs to open a group of citations: the document, the place, and every quote from it there. */
export function viewerTarget(group: CitationGroup): ViewerTarget {
  const c = group.first;
  return { file: c.file, page: c.page, sheet: c.sheet, section: c.section, quotes: group.citations.map((x) => x.quote) };
}

/** One chip per document and place; it opens to show the quotes and a way to open the document (#21, #22). */
export function CitationChip({ group, onOpen }: { group: CitationGroup; onOpen: () => void }) {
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
