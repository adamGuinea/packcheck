import { useCallback, useEffect, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { apiBlob } from "../api";
import { loadPdf, PdfPage } from "./PdfPage";

export interface ViewerTarget {
  file: string;
  /** For PDFs and images; Word and Excel are cited by section or sheet (ASK-5). */
  page: number | null;
  sheet: string | null;
  section: string | null;
  quotes: string[];
}

export type DocumentKind = "pdf" | "image" | "other";

export function documentKind(file: string): DocumentKind {
  const ext = file.toLowerCase().split(".").at(-1) ?? "";
  if (ext === "pdf") return "pdf";
  if (["jpg", "jpeg", "png", "gif", "webp"].includes(ext)) return "image";
  return "other";
}

/**
 * The cited document, opened at the cited page with the quotes highlighted (#22). PDFs are drawn with pdf.js;
 * photos are shown as images; Word and Excel can't be shown in a browser, so the viewer gives the cited section or
 * sheet, the quotes and a download (WEB-5).
 */
export function DocumentViewer({ target, onClose }: { target: ViewerTarget; onClose: () => void }) {
  const kind = documentKind(target.file);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(target.page ?? 1);
  const [highlighted, setHighlighted] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    setBlob(null);
    setPdf(null);
    setError(null);
    setPage(target.page ?? 1);
    apiBlob(`/documents/${encodeURIComponent(target.file)}`)
      .then(async (b) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(b);
        setBlob(b);
        setUrl(objectUrl);
        if (kind === "pdf") setPdf(await loadPdf(await b.arrayBuffer()));
      })
      .catch((e: unknown) => !cancelled && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [target, kind]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const onHighlight = useCallback((n: number) => setHighlighted(n), []);
  const where = target.page != null ? `page ${target.page}` : target.sheet ? `sheet ${target.sheet}` : target.section;

  return (
    <div className="viewer-backdrop" onClick={onClose}>
      <aside className="viewer" role="dialog" aria-label={`Document: ${target.file}`} onClick={(e) => e.stopPropagation()}>
        <header className="viewer-head">
          <div>
            <strong>{target.file}</strong>
            {where && <span className="muted"> · cited at {where}</span>}
          </div>
          <div className="viewer-actions">
            {url && (
              <a className="button-link" href={url} download={target.file}>
                Download
              </a>
            )}
            <button type="button" onClick={onClose} aria-label="Close the document">
              Close
            </button>
          </div>
        </header>

        {error && <p className="error">Couldn't open the document: {error}</p>}
        {!blob && !error && <p className="muted">Opening…</p>}

        {kind === "pdf" && pdf && (
          <>
            <div className="viewer-pages">
              <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                Previous
              </button>
              <span>
                Page {page} of {pdf.numPages}
              </span>
              <button type="button" disabled={page >= pdf.numPages} onClick={() => setPage(page + 1)}>
                Next
              </button>
              {page === (target.page ?? 1) && highlighted !== null && (
                <span className="muted small">
                  {highlighted > 0
                    ? "Cited words highlighted."
                    : "The cited words aren't in this page's text layer (a scan, or different wording): see the quotes below."}
                </span>
              )}
            </div>
            <PdfPage pdf={pdf} pageNumber={page} quotes={page === (target.page ?? 1) ? target.quotes : []} onHighlight={onHighlight} />
          </>
        )}

        {kind === "image" && url && <img className="viewer-image" src={url} alt={target.file} />}

        {kind === "other" && blob && (
          <p className="muted">
            Word and Excel files can't be shown in the browser. The citation is in{" "}
            {target.sheet ? `the ${target.sheet} sheet` : target.section ? `the section "${target.section}"` : "this file"}:
            download it to see it in full.
          </p>
        )}

        <div className="viewer-quotes">
          <span className="muted small">Cited words</span>
          {target.quotes.map((q, i) => (
            <blockquote key={i}>“{q}”</blockquote>
          ))}
        </div>
      </aside>
    </div>
  );
}
