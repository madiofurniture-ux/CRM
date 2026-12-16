import { useEffect, useState } from "react";
import api from "@/lib/api";
import { inr, inrFull } from "@/lib/format";
const DIVISION_COLORS = { Furniture: "#2a78d6", MAP: "#eb6834", "D&W": "#1baf7a", Other: "#a3a3a3" };

/**
 * Promoters' quick table (owner's ask, Dec 16 2026): walk-ins, leads, quotations and sales by division for this week,
 * last week, this month, last month and this financial year, from GET /analytics/division-metrics. Values are
 * before GST. Like a Salesforce matrix report (division rows, period picked by a chip) or a Dynamics 365 view
 * filter; the four counts sit on top so the funnel reads at a glance, and a month-by-month table follows.
 */
const DIV_LABEL = { Furniture: "Furniture", MAP: "Architectural Plasters", "D&W": "Doors & Windows", Other: "Other" };
const COUNTS = [["walkins", "Walk-ins"], ["leads", "Leads"], ["quotes", "Quotations"], ["sales", "Sales"]];
const card = "bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] shadow-[var(--shadow-card)] min-w-0";
const n = (v) => (v ?? 0).toLocaleString("en-IN");
const monthLabel = (k) => {
  const [y, m] = String(k).split("-").map(Number);
  return new Date(y, (m || 1) - 1, 1).toLocaleString("en-IN", { month: "short", year: "2-digit" });
};

export default function DivisionMetrics() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  const [period, setPeriod] = useState("month");
  const [showMonths, setShowMonths] = useState(false);

  useEffect(() => {
    let live = true;
    api.get("/analytics/division-metrics", { skipCache: true })
      .then((r) => live && setData(r.data))
      .catch(() => live && setError(true));
    return () => { live = false; };
  }, []);

  if (error) {
    return <section className={`${card} p-4 text-sm text-[var(--color-text-muted)]`} data-testid="division-metrics">
      Division metrics could not load. Try Refresh.
    </section>;
  }
  if (!data) {
    return <section className={`${card} p-4 h-40 animate-pulse`} data-testid="division-metrics" aria-busy="true" />;
  }

  const rows = data.table?.[period] || {};
  const total = rows.Total || {};
  const divs = data.divisions || [];

  return (
    <section className={`${card} p-4 sm:p-5`} data-testid="division-metrics">
      <header className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div>
          <h2 className="font-heading font-bold text-base text-[var(--color-text)]">Walk-ins to sales, by division</h2>
          <p className="text-xs text-[var(--color-text-muted)]">Quotation and sale values before GST</p>
        </div>
        <div className="flex flex-wrap gap-1" role="tablist" aria-label="Period">
          {(data.periods || []).map((p) => (
            <button key={p.key} type="button" role="tab" aria-selected={period === p.key}
                    onClick={() => setPeriod(p.key)} data-testid={`metrics-period-${p.key}`}
                    className={`text-xs px-2.5 py-1 rounded-full border ${period === p.key
                      ? "bg-[var(--color-primary)] text-white border-[var(--color-primary)]"
                      : "border-[var(--color-border)] text-[var(--color-text-muted)]"}`}>
              {p.label}
            </button>
          ))}
        </div>
      </header>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-4">
        {COUNTS.map(([k, label]) => (
          <div key={k} className="rounded-[var(--radius-md,10px)] bg-[var(--color-bg,#f6f5f2)] px-3 py-2">
            <div className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">{label}</div>
            <div className="font-heading font-bold text-xl tabular-nums text-[var(--color-text)] pulse-kpi-value"
                 data-testid={`metrics-total-${k}`}>{n(total[k])}</div>
            {k === "quotes" || k === "sales" ? (
              <div className="text-xs tabular-nums text-[var(--color-text-muted)]">
                {inr(total[k === "quotes" ? "quote_value" : "sale_value"])}
              </div>
            ) : null}
          </div>
        ))}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm tabular-nums" data-testid="metrics-table">
          <thead>
            <tr className="text-left text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">
              <th className="py-1.5 pr-3 font-semibold">Division</th>
              <th className="py-1.5 px-2 font-semibold text-right">Walk-ins</th>
              <th className="py-1.5 px-2 font-semibold text-right">Leads</th>
              <th className="py-1.5 px-2 font-semibold text-right">Quotes</th>
              <th className="py-1.5 px-2 font-semibold text-right">Quote value</th>
              <th className="py-1.5 px-2 font-semibold text-right">Sales</th>
              <th className="py-1.5 pl-2 font-semibold text-right">Sale value</th>
            </tr>
          </thead>
          <tbody>
            {[...divs, "Total"].map((d) => {
              const r = rows[d] || {};
              const isTotal = d === "Total";
              return (
                <tr key={d} className={`border-t border-[var(--color-border)] ${isTotal ? "font-bold" : ""}`}>
                  <td className="py-2 pr-3 whitespace-nowrap">
                    {!isTotal && <span className="inline-block w-2.5 h-2.5 rounded-full mr-2 align-middle"
                                       style={{ background: DIVISION_COLORS[d] }} aria-hidden="true" />}
                    {isTotal ? "All divisions" : DIV_LABEL[d] || d}
                  </td>
                  <td className="py-2 px-2 text-right">{n(r.walkins)}</td>
                  <td className="py-2 px-2 text-right">{n(r.leads)}</td>
                  <td className="py-2 px-2 text-right">{n(r.quotes)}</td>
                  <td className="py-2 px-2 text-right" title={inrFull(r.quote_value)}>{inr(r.quote_value)}</td>
                  <td className="py-2 px-2 text-right">{n(r.sales)}</td>
                  <td className="py-2 pl-2 text-right" title={inrFull(r.sale_value)}>{inr(r.sale_value)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-[11px] text-[var(--color-text-muted)]">
        A walk-in or lead asking for more than one division counts under each, and once in All divisions.
        Sales made from quotations by mistake before 13 Dec may still be included until they are reopened.
      </p>

      <button type="button" className="mt-3 text-xs font-semibold text-[var(--color-primary)]"
              onClick={() => setShowMonths((v) => !v)} data-testid="metrics-months-toggle">
        {showMonths ? "Hide month by month" : "Show month by month this financial year"}
      </button>
      {showMonths && (
        <div className="overflow-x-auto mt-2">
          <table className="w-full text-xs tabular-nums" data-testid="metrics-monthly">
            <thead>
              <tr className="text-left text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">
                <th className="py-1 pr-2">Month</th>
                {divs.map((d) => <th key={d} className="py-1 px-2 text-right">{DIV_LABEL[d] || d} quotes / sales</th>)}
                <th className="py-1 pl-2 text-right">Total quotes / sales</th>
              </tr>
            </thead>
            <tbody>
              {(data.monthly || []).map((m) => (
                <tr key={m.month} className="border-t border-[var(--color-border)]">
                  <td className="py-1.5 pr-2 whitespace-nowrap">{monthLabel(m.month)}</td>
                  {[...divs, "Total"].map((d) => (
                    <td key={d} className={`py-1.5 px-2 text-right whitespace-nowrap ${d === "Total" ? "font-bold" : ""}`}>
                      {n(m[d]?.quotes)} · {inr(m[d]?.quote_value)} / {n(m[d]?.sales)} · {inr(m[d]?.sale_value)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
