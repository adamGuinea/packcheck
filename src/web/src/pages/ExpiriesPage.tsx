import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { apiFetch } from "../api";
import { type Citation, CitationChip, groupCitations, viewerTarget } from "../citations";
import { DocumentViewer, documentKind, type ViewerTarget } from "../viewer/DocumentViewer";

// Shapes from the API (src/api/README.md: GET /expiries).

export interface ExpirySource {
  file: string;
  page: number | null;
  sheet: string | null;
}

export interface ExpiryItem {
  what: string;
  holder: string;
  kind: string;
  dateType: "expires" | "due" | string;
  date: string;
  due: string;
  derived: boolean;
  rule: string | null;
  status: "expired" | "expiring" | "current" | string;
  daysLeft: number;
  replacedBy: string | null;
  quote: string;
  column: string | null;
  sources: ExpirySource[];
  file: string;
  documentNumber: string | null;
  page: number | null;
  sheet: string | null;
  section: string | null;
}

export interface ExpiryRegister {
  checkDate: string;
  expiringDays: number;
  model: string | null;
  builtAt: string | null;
  summary: { items: number; expired: number; expiring: number; current: number; expiredNotReplaced: number; derived: number };
  items: ExpiryItem[];
}

/** The filters #37 asks for: everything, what has passed, and what falls due within 30, 60 or 90 days. */
export const FILTERS = [
  { id: "all", label: "All" },
  { id: "expired", label: "Expired" },
  { id: "30", label: "Within 30 days" },
  { id: "60", label: "Within 60 days" },
  { id: "90", label: "Within 90 days" },
] as const;
export type FilterId = (typeof FILTERS)[number]["id"];

export function matches(item: Pick<ExpiryItem, "daysLeft">, filter: FilterId): boolean {
  if (filter === "all") return true;
  if (filter === "expired") return item.daysLeft < 0;
  return item.daysLeft >= 0 && item.daysLeft <= Number(filter);
}

const KINDS: Record<string, string> = {
  training: "Training",
  inspection: "Inspection",
  sds: "Safety data sheet review",
  calibration: "Calibration",
  insurance: "Insurance",
  licence: "Licence",
};

/** A yyyy-MM-dd date as "1 February 2027". Read as UTC, so the day never shifts with the viewer's time zone. */
export function longDate(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-AU", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function daysLeftText(days: number): string {
  if (days === 0) return "Today";
  const n = Math.abs(days);
  const unit = n === 1 ? "day" : "days";
  return days < 0 ? `${n} ${unit} ago` : `${n} ${unit}`;
}

/**
 * The document the date was read from, as a citation chip with its quote. Word and Excel are cited by sheet or
 * section, not page (ASK-5). The quote and the register's check (EXP-3) are for this source only.
 */
export function itemCitation(item: ExpiryItem): Citation {
  return {
    file: item.file,
    documentNumber: item.documentNumber,
    title: item.column ? `column "${item.column}"` : null,
    revision: null,
    superseded: false,
    page: documentKind(item.file) === "other" ? null : item.page,
    sheet: item.sheet,
    section: item.section,
    quote: item.quote,
    quoteVerified: true,
  };
}

/** Other documents that record the same date (EXP-5), such as a photo of the certificate: opened without a quote. */
export function otherSources(item: ExpiryItem): ViewerTarget[] {
  return item.sources
    .filter((s) => s.file !== item.file)
    .map((s) => ({
      file: s.file,
      page: documentKind(s.file) === "other" ? null : s.page,
      sheet: s.sheet,
      section: null,
      quotes: [],
    }));
}

/** The expiry register (#37, built in #19): every expiry and due date in the pack, soonest first. */
export function ExpiriesPage() {
  const [params, setParams] = useSearchParams();
  const asAt = params.get("date");
  const [register, setRegister] = useState<ExpiryRegister | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<FilterId>("all");
  const [viewing, setViewing] = useState<ViewerTarget | null>(null);

  useEffect(() => {
    let current = true;
    setError(null);
    apiFetch<ExpiryRegister>(`/expiries${asAt ? `?checkDate=${encodeURIComponent(asAt)}` : ""}`)
      .then((r) => current && setRegister(r))
      .catch((e: unknown) => current && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      current = false;
    };
  }, [asAt]);

  const counts = useMemo(
    () => Object.fromEntries(FILTERS.map((f) => [f.id, register?.items.filter((i) => matches(i, f.id)).length ?? 0])),
    [register],
  );
  const items = useMemo(() => register?.items.filter((i) => matches(i, filter)) ?? [], [register, filter]);

  function changeDate(value: string) {
    if (!value) return;
    setParams((p) => {
      const next = new URLSearchParams(p);
      next.set("date", value);
      return next;
    });
  }

  return (
    <section className="panel expiries">
      <h1>Expiries</h1>
      <p className="muted">
        Every expiry and due date in the pack: insurance, licences, training, inspections and safety data sheet reviews, soonest
        first. Change the check date to see what will have lapsed by then.
      </p>

      <div className="gaps-controls">
        <label>
          <span className="muted small">Check date</span>
          <input
            type="date"
            value={register?.checkDate ?? asAt ?? ""}
            min="2000-01-01"
            max="2100-12-31"
            onChange={(e) => changeDate(e.target.value)}
          />
        </label>
        {asAt && (
          <button type="button" className="secondary" onClick={() => setParams({})}>
            Back to the pack's check date
          </button>
        )}
      </div>

      {error && <p className="error">{error}</p>}
      {!register && !error && <p className="muted">Loading…</p>}

      {register && (
        <>
          <p className="muted small">
            As at {longDate(register.checkDate)}: {register.summary.expired} expired, {register.summary.expiring} due within{" "}
            {register.expiringDays} days, {register.summary.current} current. Every date was checked against its document when
            the register was built.
          </p>

          <div className="status-filter" role="group" aria-label="Filter by when it falls due">
            {FILTERS.map((f) => (
              <button
                key={f.id}
                type="button"
                className={`pill${f.id === "expired" ? " status-expired" : ""}${filter === f.id ? " on" : ""}`}
                aria-pressed={filter === f.id}
                onClick={() => setFilter(f.id)}
              >
                {f.label} {counts[f.id]}
              </button>
            ))}
          </div>

          {items.length === 0 ? (
            <p className="muted">Nothing {filter === "expired" ? "has expired" : "falls due in that time"} at this check date.</p>
          ) : (
            <div className="table-wrap">
              <table className="matrix register">
                <thead>
                  <tr>
                    <th>Item</th>
                    <th>Holder</th>
                    <th>Expiry or due date</th>
                    <th>Days left</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item, i) => (
                    <Row key={`${item.file}|${item.what}|${item.holder}|${item.due}|${i}`} item={item} onOpen={setViewing} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {viewing && <DocumentViewer target={viewing} onClose={() => setViewing(null)} />}
    </section>
  );
}

function Row({ item, onOpen }: { item: ExpiryItem; onOpen: (t: ViewerTarget) => void }) {
  const others = otherSources(item);
  const label = item.status === "expired" ? "Expired" : item.status === "expiring" ? "Due soon" : "Current";
  const badge = item.status === "expired" ? "expired" : item.status === "expiring" ? "partial" : "met";
  const kind = KINDS[item.kind] ?? item.kind;
  return (
    <tr>
      <td>
        {kind.toLowerCase() !== item.what.toLowerCase() && <span className="muted small">{kind}</span>}
        <div>{item.what}</div>
      </td>
      <td data-label="Holder">{item.holder}</td>
      <td data-label="Expiry or due date">
        <span className="muted small">{item.dateType === "expires" ? "Expires" : "Due"}</span>
        <div>{longDate(item.due)}</div>
        {item.derived && <div className="muted small">Worked out: {item.rule}</div>}
      </td>
      <td data-label="Days left">
        <span className={`badge status-${badge}`}>{label}</span>
        <div className="small">{daysLeftText(item.daysLeft)}</div>
        {item.replacedBy && <div className="muted small">Renewed: in date to {longDate(item.replacedBy)}</div>}
      </td>
      <td data-label="Source">
        <ul className="citations">
          {groupCitations([itemCitation(item)]).map((g) => (
            <CitationChip key={g.key} group={g} onOpen={() => onOpen(viewerTarget(g))} />
          ))}
        </ul>
        {others.length > 0 && (
          <div className="muted small">
            Also in{" "}
            {others.map((t, i) => (
              <span key={t.file}>
                {i > 0 && ", "}
                <button type="button" className="link" onClick={() => onOpen(t)}>
                  {t.file}
                </button>
              </span>
            ))}
          </div>
        )}
      </td>
    </tr>
  );
}
