import { useEffect, useState } from "react";
import { apiFetch } from "../api";

interface ExpirySummary {
  items: number;
  expired: number;
  expiring: number;
  current: number;
}

interface ExpiryRegister {
  checkDate: string;
  expiringDays: number;
  summary: ExpirySummary;
}

/** The pack at a glance. For now: the expiry summary, which also shows signed-in API calls working (#20). */
export function PackPage() {
  const [register, setRegister] = useState<ExpiryRegister | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<ExpiryRegister>("/expiries")
      .then(setRegister)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  return (
    <section className="panel">
      <h1>Pack</h1>
      <p>The supplier's document pack: Isaac Valley Hydraulics, a fictional company.</p>
      {error && <p className="error">Couldn't reach the API: {error}</p>}
      {!register && !error && <p>Loading…</p>}
      {register && (
        <dl className="stats" aria-label="Expiry summary">
          <div>
            <dt>Expired</dt>
            <dd>{register.summary.expired}</dd>
          </div>
          <div>
            <dt>Expiring within {register.expiringDays} days</dt>
            <dd>{register.summary.expiring}</dd>
          </div>
          <div>
            <dt>Current</dt>
            <dd>{register.summary.current}</dd>
          </div>
          <div>
            <dt>Check date</dt>
            <dd>{new Date(register.checkDate).toLocaleDateString("en-AU", { day: "numeric", month: "long", year: "numeric" })}</dd>
          </div>
        </dl>
      )}
    </section>
  );
}
