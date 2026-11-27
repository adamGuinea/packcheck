import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { findQuoteItems } from "./quoteMatch";

/** Loads pdf.js only when a PDF is opened, so the rest of the app doesn't carry it (WEB-5). */
export async function loadPdf(data: ArrayBuffer): Promise<PDFDocumentProxy> {
  const pdfjs = await import("pdfjs-dist");
  const worker = await import("pdfjs-dist/build/pdf.worker.min.mjs?url");
  pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
  return pdfjs.getDocument({ data }).promise;
}

/** One page of a PDF: the canvas, the text layer over it, and the quotes highlighted where the text layer has them. */
export function PdfPage({
  pdf,
  pageNumber,
  quotes,
  onHighlight,
}: {
  pdf: PDFDocumentProxy;
  pageNumber: number;
  quotes: string[];
  onHighlight: (found: number) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const textLayer = useRef<HTMLDivElement>(null);
  const wrapper = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let renderTask: { cancel: () => void } | null = null;
    (async () => {
      const pdfjs = await import("pdfjs-dist");
      const page = await pdf.getPage(pageNumber);
      const width = wrapper.current?.clientWidth || 800;
      const scale = Math.min(2, width / page.getViewport({ scale: 1 }).width);
      const viewport = page.getViewport({ scale });
      if (cancelled || !canvas.current || !textLayer.current || !wrapper.current) return;

      const ratio = window.devicePixelRatio || 1;
      canvas.current.width = Math.floor(viewport.width * ratio);
      canvas.current.height = Math.floor(viewport.height * ratio);
      canvas.current.style.width = `${viewport.width}px`;
      canvas.current.style.height = `${viewport.height}px`;
      wrapper.current.style.setProperty("--total-scale-factor", String(scale));
      const task = page.render({
        canvas: canvas.current,
        viewport,
        transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0],
      });
      renderTask = task;
      await task.promise;

      textLayer.current.replaceChildren();
      const layer = new pdfjs.TextLayer({
        textContentSource: await page.getTextContent(),
        container: textLayer.current,
        viewport,
      });
      await layer.render();
      if (cancelled) return;
      const hits = new Set<number>();
      for (const q of quotes) for (const i of findQuoteItems(layer.textContentItemsStr, q)) hits.add(i);
      hits.forEach((i) => layer.textDivs[i]?.classList.add("hit"));
      layer.textDivs[Math.min(...hits)]?.scrollIntoView?.({ block: "center" });
      onHighlight(hits.size);
    })().catch((e: unknown) => {
      if (!cancelled && !(e instanceof Error && e.name === "RenderingCancelledException")) {
        setError(e instanceof Error ? e.message : String(e));
      }
    });
    return () => {
      cancelled = true;
      renderTask?.cancel();
    };
  }, [pdf, pageNumber, quotes, onHighlight]);

  if (error) return <p className="error">Couldn't show this page: {error}</p>;
  return (
    <div className="pdf-page" ref={wrapper}>
      <canvas ref={canvas} />
      <div className="textLayer" ref={textLayer} />
    </div>
  );
}
