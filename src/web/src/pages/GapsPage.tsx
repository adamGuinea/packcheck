import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError, apiBlob, apiFetch } from "../api";
import { type Citation, CitationChip, groupCitations, viewerTarget } from "../citations";
import { DocumentViewer, type ViewerTarget } from "../viewer/DocumentViewer";

// Shapes from the API (src/api/README.md: GET /principals, GET /gaps/reports/{document}, POST /gaps/runs).

export interface GapSummary {
  requirements: number;
  byStatus: Record<string, number>;
  byApplies: Record<string, number>;
  outsideRequirements?: number;
}

export interface Principal {
  id: string;
  title: string;
  publisher: string;
  requirements: number;
  lastCheckedAt: string | null;
  lastSummary: GapSummary | null;
}

export interface GapItem {
  id: string;
  requirement: string;
  category: string;
  condition: string | null;
  principalPage: number;
  status: string;
  applies: string;
  reason: string;
  citations: Citation[];
  packFindings: string[] | null;
  error: string | null;
}

export interface PackFinding {
  id: string;
  check: string;
  category: string;
  status: string;
  reason: string;
  file: string;
  page: number | null;
  sheet: string | null;
  section: string | null;
  quote: string;
}

export interface PackFindingUse {
  finding: PackFinding;
  requirementIds: string[];
  outsideRequirements: boolean;
}

export interface GapReport {
  document: string;
  title: string;
  publisher: string;
  supplier: string | null;
  checkDate: string;
  checkedAt: string | null;
  summary: GapSummary;
  items: GapItem[];
  packFindings: PackFindingUse[];
}

export interface GapRun {
  id: string;
  status: "running" | "finished" | "failed";
  done: number;
  total: number;
  error: string | null;
}

export const STATUSES = ["Missing", "Expired", "Partial", "Met", "Error"] as const;
const POLL_MS = 3000;

function date(iso: string, withTime = false): string {
  return new Date(iso).toLocaleString("en-AU", {
    day: "numeric",
    month: "long",
    year: "numeric",
    ...(withTime ? { hour: "numeric", minute: "2-digit" } : {}),
  });
}

/** The items to show: those with the chosen status, gaps first (Missing, Expired, Partial, then Met), else in order. */
export function visibleItems(items: GapItem[], status: string | null): GapItem[] {
  const rank = (s: string) => {
    const i = (STATUSES as readonly string[]).indexOf(s);
    return i < 0 ? STATUSES.length : i;
  };
  return items
    .map((item, i) => ({ item, i }))
    .filter(({ item }) => !status || item.status === status)
    .sort((a, b) => rank(a.item.status) - rank(b.item.status) || a.i - b.i)
    .map(({ item }) => item);
}

export function lowerFirst(s: string): string {
  return s ? s[0].toLowerCase() + s.slice(1) : s;
}

/** The file name the API gives an export (GapExport.FileName), for the browser's download. */
export function exportName(report: Pick<GapReport, "document" | "checkDate">, format: "csv" | "pdf"): string {
  return `packcheck-gaps-${report.document}-${report.checkDate}.${format}`;
}

/** Fetches an export with the token and hands it to the browser as a download (#24). */
export async function download(report: GapReport, format: "csv" | "pdf"): Promise<void> {
  const blob = await apiBlob(`/gaps/reports/${encodeURIComponent(report.document)}/export.${format}`);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = exportName(report, format);
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function packTarget(f: PackFinding): ViewerTarget {
  return { file: f.file, page: f.page, sheet: f.sheet, section: f.section, quotes: f.quote ? [f.quote] : [] };
}

/** The gap matrix (#23): the pack checked against a principal's requirements, one row per requirement. */
export function GapsPage() {
  const [params, setParams] = useSearchParams();
  const [principals, setPrincipals] = useState<Principal[] | null>(null);
  const [report, setReport] = useState<GapReport | null>(null);
  const [run, setRun] = useState<GapRun | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [viewing, setViewing] = useState<ViewerTarget | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState<"csv" | "pdf" | null>(null);
  const selected = params.get("principal") ?? principals?.[0]?.id ?? null;

  const loadPrincipals = useCallback(
    () =>
      apiFetch<Principal[]>("/principals")
        .then((list) => setPrincipals([...list].sort((a, b) => a.title.localeCompare(b.title))))
        .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e))),
    [],
  );

  const loadReport = useCallback((id: string) => {
    setReport(null);
    apiFetch<GapReport>(`/gaps/reports/${encodeURIComponent(id)}`)
      .then(setReport)
      .catch((e: unknown) => {
        if (!(e instanceof ApiError && e.status === 404)) setError(e instanceof Error ? e.message : String(e));
      });
  }, []);

  useEffect(() => void loadPrincipals(), [loadPrincipals]);
  useEffect(() => {
    if (selected) loadReport(selected);
    setStatus(null);
  }, [selected, loadReport]);

  // While a check runs, ask how far it's got every few seconds; when it ends, load its report.
  useEffect(() => {
    if (!run || run.status !== "running") return;
    const timer = window.setTimeout(() => {
      apiFetch<GapRun>(`/gaps/runs/${run.id}`)
        .then((next) => {
          setRun(next);
          if (next.status === "finished" && selected) {
            loadReport(selected);
            void loadPrincipals();
          }
        })
        .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
    }, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [run, selected, loadReport, loadPrincipals]);

  const principal = principals?.find((p) => p.id === selected) ?? null;

  function startRun() {
    if (!selected || !principal) return;
    const ok = window.confirm(
      `Check the pack against all ${principal.requirements} requirements of ${principal.title}? ` +
        "It makes one model call per requirement: roughly USD 1 to 2.50 and 8 to 20 minutes.",
    );
    if (!ok) return;
    setError(null);
    apiFetch<GapRun>("/gaps/runs", { method: "POST", body: JSON.stringify({ document: selected }) })
      .then(setRun)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }

  const items = useMemo(() => (report ? visibleItems(report.items, status) : []), [report, status]);
  const findings = useMemo(() => new Map(report?.packFindings.map((u) => [u.finding.id, u.finding]) ?? []), [report]);
  const outside = report?.packFindings.filter((u) => u.outsideRequirements) ?? [];
  const running = run?.status === "running";

  return (
    <section className="panel gaps">
      <h1>Gap matrix</h1>
      <p className="muted">The supplier's pack checked against a principal's requirements: Met, Partial, Missing or Expired for each, with the evidence.</p>

      <div className="gaps-controls">
        <label>
          <span className="muted small">Principal's requirements</span>
          <select
            value={selected ?? ""}
            disabled={!principals?.length || running}
            onChange={(e) => setParams({ principal: e.target.value })}
          >
            {principals?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title} ({p.publisher}), {p.requirements} requirements
              </option>
            ))}
          </select>
        </label>
        <button type="button" onClick={startRun} disabled={!principal || running}>
          {running ? "Checking…" : report ? "Run a new check" : "Run the check"}
        </button>
      </div>

      {running && run && (
        <div className="progress" role="status">
          <progress max={run.total || 1} value={run.done} />
          <span className="small">
            {run.total ? `${run.done} of ${run.total} requirements checked` : "Starting…"} · you can leave this page and come back
          </span>
        </div>
      )}
      {run?.status === "failed" && <p className="error">The check failed: {run.error}</p>}
      {error && <p className="error">{error}</p>}
      {principals?.length === 0 && (
        <p className="muted">No principal documents have been extracted yet. Run: uv run python -m requirements</p>
      )}
      {principal && !report && !running && !error && <p className="muted">No check has been saved for this principal yet.</p>}

      {report && (
        <>
          <div className="exports">
            {(["csv", "pdf"] as const).map((format) => (
              <button
                key={format}
                type="button"
                className="secondary"
                disabled={exporting !== null || running}
                onClick={() => {
                  setExporting(format);
                  download(report, format)
                    .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
                    .finally(() => setExporting(null));
                }}
              >
                {exporting === format ? "Preparing…" : `Download ${format.toUpperCase()}`}
              </button>
            ))}
          </div>
          <p className="muted small">
            Checked {report.checkedAt ? date(report.checkedAt, true) : "(time not recorded)"}, as at the check date {date(report.checkDate)}
            {report.supplier ? `, for ${report.supplier}` : ""}.
          </p>

          <div className="status-filter" role="group" aria-label="Filter by status">
            <button type="button" className={status === null ? "pill on" : "pill"} onClick={() => setStatus(null)}>
              All {report.items.length}
            </button>
            {STATUSES.filter((s) => report.summary.byStatus[s]).map((s) => (
              <button
                key={s}
                type="button"
                className={`pill status-${s.toLowerCase()}${status === s ? " on" : ""}`}
                onClick={() => setStatus(status === s ? null : s)}
              >
                {s} {report.summary.byStatus[s]}
              </button>
            ))}
          </div>

          <div className="table-wrap">
            <table className="matrix">
              <thead>
                <tr>
                  <th>Requirement</th>
                  <th>Status</th>
                  <th>Why</th>
                  <th>Evidence</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <Row key={item.id} item={item} findings={findings} onOpen={setViewing} />
                ))}
              </tbody>
            </table>
          </div>

          {outside.length > 0 && (
            <section className="outside">
              <h2>Outside the principal's requirements</h2>
              <p className="muted small">
                Problems found in the pack that none of these requirements asks about. A reviewer should still see them.
              </p>
              <ul>
                {outside.map(({ finding: f }) => (
                  <li key={f.id}>
                    <span className={`badge status-${f.status.toLowerCase()}`}>{f.status}</span> {f.reason}{" "}
                    <button type="button" className="link" onClick={() => setViewing(packTarget(f))}>
                      Open {f.file}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}

      {viewing && <DocumentViewer target={viewing} onClose={() => setViewing(null)} />}
    </section>
  );
}

function Row({
  item,
  findings,
  onOpen,
}: {
  item: GapItem;
  findings: Map<string, PackFinding>;
  onOpen: (t: ViewerTarget) => void;
}) {
  const used = (item.packFindings ?? []).map((id) => findings.get(id)).filter((f): f is PackFinding => !!f);
  return (
    <tr>
      <td>
        <span className="muted small">
          {item.id} · p. {item.principalPage}
        </span>
        <div>{item.requirement}</div>
        {item.condition && <div className="muted small">Applies {lowerFirst(item.condition)}</div>}
      </td>
      <td data-label="Status">
        <span className={`badge status-${item.status.toLowerCase()}`}>{item.status}</span>
        {item.applies === "unclear" && <div className="muted small">may not apply</div>}
        {item.applies === "no" && <div className="muted small">doesn't apply</div>}
      </td>
      <td data-label="Why">
        {item.reason}
        {item.error && <div className="error small">{item.error}</div>}
        {used.length > 0 && (
          <ul className="used">
            {used.map((f) => (
              <li key={f.id} className="small">
                <button type="button" className="link" onClick={() => onOpen(packTarget(f))}>
                  {f.file}
                </button>
                : {f.reason}
              </li>
            ))}
          </ul>
        )}
      </td>
      <td data-label="Evidence">
        <ul className="citations">
          {groupCitations(item.citations).map((g) => (
            <CitationChip key={g.key} group={g} onOpen={() => onOpen(viewerTarget(g))} />
          ))}
        </ul>
      </td>
    </tr>
  );
}
