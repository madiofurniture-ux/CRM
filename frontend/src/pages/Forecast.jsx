import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Target } from "lucide-react";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import ErrorState from "@/components/ErrorState";
import EmptyState from "@/components/EmptyState";
import Dialog from "@/components/ui/Dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useTenantConfig } from "@/context/TenantConfigContext";
import api, { formatApiError } from "@/lib/api";
import { inr, inrFull, fmtDate, expandLakhCroreShorthand } from "@/lib/format";

/**
 * Sales forecast (docs/FORECAST.md; backend/forecast.py): the deals board's deals by the month they should close, in
 * the categories Salesforce Forecasts and Dynamics 365 forecasting both use (Won, Commit, Best case, Pipeline), with
 * the weighted forecast against the month's sales target. Open deals whose close date has passed, or that have none,
 * are listed apart so the rep updates or closes them. The admin and promoters set the monthly targets here.
 */
const MONTH_FMT = new Intl.DateTimeFormat("en-IN", { month: "short", year: "numeric", timeZone: "UTC" });
export const monthLabel = (key) => {
  const [y, m] = String(key || "").split("-").map(Number);
  return y && m ? MONTH_FMT.format(new Date(Date.UTC(y, m - 1, 1))) : key;
};

/** Width (0-100) of a figure against the biggest figure on the chart. */
export const share = (v, max) => (max > 0 ? Math.max(0, Math.min(100, Math.round((Number(v) || 0) * 100 / max))) : 0);

const CATS = [
  ["won", "Won", "Deals won this month"],
  ["commit", "Commit", "Open deals at 70% chance or more"],
  ["best_case", "Best case", "Open deals at 50-69%"],
  ["pipeline", "Pipeline", "Other open deals"],
];

export default function Forecast() {
  const { divisions } = useTenantConfig();
  const [months, setMonths] = useState(6);
  const [division, setDivision] = useState("");
  const [owner, setOwner] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ months: String(months) });
      if (division) params.set("division", division);
      if (owner) params.set("owner", owner);
      const { data: d } = await api.get(`/forecast?${params}`, { skipCache: true });
      setData(d);
    } catch (e) {
      setError(e?.response?.status === 401 || e?.response?.status === 403 ? "unauthorized" : "error");
    } finally {
      setLoading(false);
    }
  }, [months, division, owner]);
  useEffect(() => { load(); }, [load]);

  const rows = data?.months || [];
  const now = rows[0];
  const max = Math.max(1, ...rows.map((r) => Math.max(r.won + r.commit + r.best_case + r.pipeline, r.target || 0)));
  const select = "px-3 py-1.5 text-sm rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]";

  return (
    <>
      <Topbar title="Sales Forecast" subtitle="What should close each month, against the target"
              actions={data?.can_set_targets ? (
                <button type="button" onClick={() => setEditing(true)} data-testid="forecast-set-targets"
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] hover:bg-[var(--color-surface-muted)]">
                  <Target size={15} aria-hidden="true" /> Targets
                </button>) : null} />
      <SectionTabs group="quotes" />
      <div className="p-4 sm:p-6 space-y-5" data-testid="forecast-page">
        <div className="flex flex-wrap items-center gap-2" data-testid="forecast-filters">
          <select value={months} onChange={(e) => setMonths(Number(e.target.value))} aria-label="Months" className={select}
                  data-testid="forecast-months">
            {[3, 6, 12].map((n) => <option key={n} value={n}>Next {n} months</option>)}
          </select>
          <select value={division} onChange={(e) => setDivision(e.target.value)} aria-label="Division" className={select}
                  data-testid="forecast-division">
            <option value="">All divisions</option>
            {(divisions || []).map((d) => <option key={d.id} value={d.slug}>{d.slug}</option>)}
          </select>
          <select value={owner} onChange={(e) => setOwner(e.target.value)} aria-label="Owner" className={select}
                  data-testid="forecast-owner">
            <option value="">Everyone</option>
            {(data?.owners || []).map((o) => <option key={o} value={o}>{o}</option>)}
          </select>
        </div>

        {error ? (
          <ErrorState title={error === "unauthorized" ? "You don't have access to the forecast" : "Couldn't load the forecast"}
                      hint={error === "unauthorized" ? undefined : "Check your connection and try again."} onRetry={load} />
        ) : loading && !data ? (
          <div className="space-y-3"><Skeleton className="h-24 w-full" /><Skeleton className="h-64 w-full" /></div>
        ) : (
          <>
            {now && (
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3" data-testid="forecast-summary">
                <Stat label={`${monthLabel(now.month)} forecast`} value={inr(now.weighted)} hint="Won + open deals × chance" />
                <Stat label="Target" value={now.target ? inr(now.target) : "Not set"}
                      hint={now.target ? (now.gap > 0 ? `${inr(now.gap)} short` : "On track") : (data?.can_set_targets ? "Set it under Targets" : "")}
                      tone={now.target ? (now.gap > 0 ? "warn" : "good") : ""} />
                <Stat label="Won so far" value={inr(now.won)}
                      hint={now.attained_pct != null ? `${now.attained_pct}% of target` : `${now.won_count} deal${now.won_count === 1 ? "" : "s"}`} />
                <Stat label="Commit" value={inr(now.commit)} hint="Likely to close this month" />
              </div>
            )}

            <section className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)]">
              <div className="overflow-x-auto">
                <table className="w-full text-sm" data-testid="forecast-table">
                  <thead className="text-xs text-[var(--color-text-muted)]">
                    <tr className="border-b border-[var(--color-border)]">
                      <th className="text-left px-3 py-2 font-medium sticky left-0 bg-[var(--color-surface)]">Month</th>
                      {CATS.map(([k, label, title]) => <th key={k} title={title} className="text-right px-3 py-2 font-medium">{label}</th>)}
                      <th className="text-right px-3 py-2 font-medium" title="Won plus each open deal's value times its chance">Forecast</th>
                      <th className="text-right px-3 py-2 font-medium">Target</th>
                      <th className="text-right px-3 py-2 font-medium">Gap</th>
                      <th className="px-3 py-2 font-medium min-w-[160px] hidden md:table-cell"><span className="sr-only">Chart</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.month} className="border-b last:border-0 border-[var(--color-border)]" data-testid={`forecast-row-${r.month}`}>
                        <td className="px-3 py-2 font-medium whitespace-nowrap sticky left-0 bg-[var(--color-surface)]">{monthLabel(r.month)}</td>
                        {CATS.map(([k]) => <td key={k} className="px-3 py-2 text-right tabular-nums whitespace-nowrap">{r[k] ? inr(r[k]) : "–"}</td>)}
                        <td className="px-3 py-2 text-right tabular-nums font-semibold whitespace-nowrap">{inr(r.weighted)}</td>
                        <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">{r.target ? inr(r.target) : "–"}</td>
                        <td className={`px-3 py-2 text-right tabular-nums whitespace-nowrap ${r.gap > 0 ? "text-[var(--color-danger,#BA0517)]" : r.gap != null ? "text-[var(--color-success,#2E844A)]" : ""}`}>
                          {r.gap == null ? "–" : r.gap > 0 ? `−${inr(r.gap)}` : `+${inr(-r.gap)}`}
                        </td>
                        <td className="px-3 py-2 hidden md:table-cell">
                          <div className="relative h-3 rounded-full bg-[var(--surface-2,#F3F3F3)] overflow-hidden" aria-hidden="true">
                            <div className="absolute inset-y-0 left-0 bg-[var(--color-primary-soft,#D8E6FE)]" style={{ width: `${share(r.weighted, max)}%` }} />
                            <div className="absolute inset-y-0 left-0 bg-[var(--color-primary,#0176D3)]" style={{ width: `${share(r.won, max)}%` }} />
                            {r.target ? <div className="absolute inset-y-0 w-0.5 bg-[var(--color-text)]" style={{ left: `${share(r.target, max)}%` }} /> : null}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                  {data?.totals && rows.length > 1 && (
                    <tfoot>
                      <tr className="border-t border-[var(--color-border)] font-semibold">
                        <td className="px-3 py-2 sticky left-0 bg-[var(--color-surface)]">Total</td>
                        {CATS.map(([k]) => <td key={k} className="px-3 py-2 text-right tabular-nums whitespace-nowrap">{inr(data.totals[k])}</td>)}
                        <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">{inr(data.totals.weighted)}</td>
                        <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">{data.totals.target ? inr(data.totals.target) : "–"}</td>
                        <td colSpan={2} />
                      </tr>
                    </tfoot>
                  )}
                </table>
              </div>
              <p className="px-3 py-2 text-xs text-[var(--color-text-muted)] border-t border-[var(--color-border)]">
                A deal's month is its quotation's valid-until date. Its chance is the rep's confidence on the quotation,
                else its stage's chance on the Workflows page. Forecast = Won + each open deal's value × its chance.
              </p>
            </section>

            <section data-testid="forecast-attention">
              <h2 className="text-sm font-semibold mb-2">
                Open deals to update{data?.attention?.length ? ` · ${data.attention.length} worth ${inr(data.attention_value)}` : ""}
              </h2>
              {!data?.attention?.length ? (
                <EmptyState title="Every open deal has a close date ahead" />
              ) : (
                <>
                  <p className="text-xs text-[var(--color-text-muted)] mb-2">
                    These deals' quotations have expired or have no valid-until date, so they are left out of the months above.
                    Extend the quotation's validity, or mark the deal won or lost.
                  </p>
                  <ul className="divide-y divide-[var(--color-border)] rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)]">
                    {data.attention.slice(0, 50).map((a) => (
                      <li key={a.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm" data-testid={`forecast-attention-${a.id}`}>
                        {a.primary_quote_id
                          ? <Link to={`/quotes/${a.primary_quote_id}`} className="font-medium underline-offset-2 hover:underline">{a.name}</Link>
                          : <span className="font-medium">{a.name}</span>}
                        <span className="text-[var(--color-text-muted)]">{a.stage}{a.owner ? ` · ${a.owner}` : ""}</span>
                        <span className="ml-auto tabular-nums">{inrFull(a.value)}</span>
                        <span className="w-full sm:w-auto text-xs text-[var(--color-text-muted)]">
                          {a.reason}{a.expected_close ? ` (${fmtDate(a.expected_close)})` : ""}
                        </span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          </>
        )}
      </div>
      {editing && <TargetsDialog months={rows.map((r) => r.month)} divisions={divisions || []}
                                 onClose={() => setEditing(false)} onSaved={() => { setEditing(false); load(); }} />}
    </>
  );
}

function Stat({ label, value, hint, tone }) {
  const hintTone = tone === "warn" ? "text-[var(--color-danger,#BA0517)]" : tone === "good" ? "text-[var(--color-success,#2E844A)]" : "text-[var(--color-text-muted)]";
  return (
    <div className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3">
      <div className="text-xs text-[var(--color-text-muted)]">{label}</div>
      <div className="text-xl font-semibold tabular-nums mt-0.5">{value}</div>
      {hint ? <div className={`text-xs mt-0.5 ${hintTone}`}>{hint}</div> : null}
    </div>
  );
}

/** Admin and promoters: a company target per month, and optionally one per division (lakh / crore shorthand works). */
export function TargetsDialog({ months, divisions, onClose, onSaved }) {
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const keys = [["_all", "Company"], ...divisions.map((d) => [String(d.slug || "").trim().toLowerCase(), d.slug])];
  useEffect(() => {
    api.get("/forecast/targets", { skipCache: true })
      .then(({ data }) => {
        const t = data?.targets || {};
        setForm(Object.fromEntries(months.map((m) => [m, Object.fromEntries(keys.map(([k]) => [k, t[m]?.[k] ? String(t[m][k]) : ""]))])));
      })
      .catch((e) => { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't load the targets"); onClose(); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const set = (m, k, v) => setForm((f) => ({ ...f, [m]: { ...f[m], [k]: v } }));
  const save = async () => {
    setSaving(true);
    try {
      const targets = Object.fromEntries(Object.entries(form).map(([m, row]) => [m, Object.fromEntries(
        Object.entries(row).map(([k, v]) => [k, Number(expandLakhCroreShorthand(v)) || 0]).filter(([, v]) => v > 0))]));
      await api.put("/forecast/targets", { targets });
      toast.success("Targets saved");
      onSaved();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save the targets");
    } finally { setSaving(false); }
  };
  return (
    <Dialog title="Monthly sales targets" onClose={onClose} size="lg"
            footer={<div className="flex justify-end gap-2">
              <button type="button" onClick={onClose} className="px-3 py-1.5 text-sm rounded-lg border border-[var(--color-border)]">Cancel</button>
              <button type="button" onClick={save} disabled={!form || saving} data-testid="forecast-targets-save"
                      className="px-3 py-1.5 text-sm rounded-lg bg-[var(--color-primary)] text-white disabled:opacity-50">{saving ? "Saving…" : "Save"}</button>
            </div>}>
      <p className="text-xs text-[var(--color-text-muted)] mb-3">
        Type amounts in rupees; 15L or 1.2Cr also work. The company figure is used when set; otherwise the division
        figures are added up. Leave a box empty for no target.
      </p>
      {!form ? <Skeleton className="h-40 w-full" /> : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="forecast-targets-table">
            <thead className="text-xs text-[var(--color-text-muted)]">
              <tr>
                <th className="text-left py-1 pr-2 font-medium">Month</th>
                {keys.map(([k, label]) => <th key={k} className="text-left py-1 px-1 font-medium">{label}</th>)}
              </tr>
            </thead>
            <tbody>
              {months.map((m) => (
                <tr key={m}>
                  <td className="py-1 pr-2 whitespace-nowrap">{monthLabel(m)}</td>
                  {keys.map(([k, label]) => (
                    <td key={k} className="py-1 px-1">
                      <input value={form[m]?.[k] ?? ""} onChange={(e) => set(m, k, e.target.value)} inputMode="decimal"
                             aria-label={`${label} target for ${monthLabel(m)}`} data-testid={`target-${m}-${k}`}
                             className="w-28 px-2 py-1 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)]" />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Dialog>
  );
}
