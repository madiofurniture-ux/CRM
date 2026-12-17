import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  ResponsiveContainer, ComposedChart, BarChart, Bar, Line, XAxis, YAxis, CartesianGrid, Tooltip, PieChart, Pie, Cell,
} from "recharts";
import { ArrowDownRight, ArrowUpRight, EyeOff, RefreshCw, Table2, BarChart3 } from "lucide-react";
import DashboardTabs from "@/components/home/DashboardTabs";
import DivisionMetrics from "@/components/home/DivisionMetrics";
import { DivisionLogo } from "@/components/BrandLogo";
import ErrorState from "@/components/ErrorState";
import api from "@/lib/api";
import { inr, inrFull, fmtDate } from "@/lib/format";
import usePersistedState from "@/hooks/usePersistedState";
import { useAuth } from "@/context/AuthContext";

// Drill-down links go only where the person can open the page: Analytics access alone doesn't open Payments or
// Outstanding (their own permissions), and a link that ends on "No access" is worse than no link. Same idea as
// Salesforce dashboard components, which open a report only for someone who can see it.
const PAGE_FOR = { sales: "sales", payments: "finance-payments", outstanding: "outstanding", quotes: "quotes" };
function useCanOpen() {
  const canAccess = useAuth()?.canAccess;
  return (to) => {
    const page = PAGE_FOR[String(to || "").split("/")[1]];
    return !!page && typeof canAccess === "function" && canAccess(page);
  };
}

/**
 * Sales & collections pulse (docs/BUSINESS_PULSE.md): how the three divisions book orders and get paid, from
 * GET /analytics/pulse (business_pulse.py). Laid out as a Salesforce Lightning dashboard / Dynamics 365 Sales Hub
 * dashboard: a row of headline tiles that open their records, the booked-vs-collected trend by division, a card
 * per division, receivables ageing, the walk-in → paid funnel and the customers who owe most.
 *
 * Chart rules (dataviz skill, as SalesDashboards.jsx): divisions keep one colour each in a fixed order (never by
 * rank), "Other" grey, one money axis (booked and collected are the same measure), a 2px surface gap between
 * stacked segments, a legend beside every multi-series chart and a table view one click away. Cash receipts are
 * left out for anyone without the cash permission; the page says so (`cash_hidden`).
 */
export const DIVISION_COLORS = { Furniture: "#2a78d6", MAP: "#eb6834", "D&W": "#1baf7a", Other: "#a3a3a3" };
const DIVS = ["Furniture", "MAP", "D&W", "Other"];
const DIV_LABEL = { Furniture: "Furniture", MAP: "Architectural Plasters", "D&W": "Doors & Windows", Other: "Other" };
const FILTERS = [["", "All divisions"], ["Furniture", "Furniture"], ["MAP", "MAP"], ["D&W", "D&W"]];
const LINE = "var(--color-text, #1e1b2e)";

const card = "bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] shadow-[var(--shadow-card)] min-w-0";
const fmt = (v, f) => (f === "money" ? inr(v) : f === "percent" ? `${v ?? 0}%` : (v ?? 0).toLocaleString("en-IN"));
const axisMoney = (v) => (v === 0 ? "0" : inr(v).replace("₹", "₹"));

function Change({ value }) {
  if (value === null || value === undefined) return null;
  const up = value >= 0;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={`inline-flex items-center gap-0.5 text-[11px] font-semibold px-1.5 py-0.5 rounded-full ${
      up ? "bg-[var(--moss-soft,#e3f0e8)] text-[var(--color-success)]" : "bg-[var(--danger-soft,#f7e3e8)] text-[var(--color-danger)]"}`}
          data-testid="kpi-change">
      <Icon size={12} aria-hidden="true" />{up ? "+" : ""}{value}%
    </span>
  );
}

function Tile({ k }) {
  const canOpen = useCanOpen();
  const body = (
    <>
      <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--color-text-muted)]">{k.label}</span>
      <span className="pulse-kpi-value font-heading text-[26px] sm:text-[28px] font-extrabold leading-tight text-[var(--color-text)] tabular-nums">
        {fmt(k.value, k.fmt)}
      </span>
      <span className="flex items-center gap-2 flex-wrap text-xs text-[var(--color-text-muted)] min-h-[20px]">
        <Change value={k.change} />
        {k.change !== undefined && k.change !== null && <span>vs same days last month</span>}
        {k.note && <span>{k.note}</span>}
        {k.avg ? <span>· average {inr(k.avg)}</span> : null}
      </span>
    </>
  );
  const cls = `${card} pulse-tile p-4 flex flex-col gap-1.5 transition hover:-translate-y-0.5 hover:shadow-lg focus-visible:outline-2`;
  return k.link && canOpen(k.link)
    ? <Link to={k.link} className={cls} data-testid={`pulse-kpi-${k.key}`}>{body}</Link>
    : <div className={cls} data-testid={`pulse-kpi-${k.key}`}>{body}</div>;
}

function Panel({ title, subtitle, table, children, testid, right }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className={`${card} p-4 sm:p-5 flex flex-col`} data-testid={testid}>
      <header className="flex items-start justify-between gap-3 mb-3">
        <div className="min-w-0">
          <h2 className="font-heading font-bold text-[15px] text-[var(--color-text)]">{title}</h2>
          {subtitle && <p className="text-xs text-[var(--color-text-muted)] mt-0.5">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {right}
          {table && (
            <button type="button" onClick={() => setAsTable((v) => !v)} aria-pressed={asTable}
                    className="p-1.5 rounded-md text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)]"
                    title={asTable ? "Show the chart" : "Show as a table"} aria-label={asTable ? "Show the chart" : "Show as a table"}>
              {asTable ? <BarChart3 size={16} /> : <Table2 size={16} />}
            </button>
          )}
        </div>
      </header>
      {asTable && table ? <SimpleTable {...table} /> : children}
    </section>
  );
}

function SimpleTable({ columns, rows }) {
  return (
    <div className="overflow-x-auto -mx-1">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">
            {columns.map((c) => <th key={c.key} className={`px-2 py-1.5 font-semibold ${c.num ? "text-right" : ""}`}>{c.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-[var(--color-border)]">
              {columns.map((c) => (
                <td key={c.key} className={`px-2 py-1.5 ${c.num ? "text-right tabular-nums" : ""}`}>
                  {c.render ? c.render(r[c.key], r) : r[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Legend({ items }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-[var(--color-text-muted)]" aria-label="Legend">
      {items.map((it) => (
        <li key={it.name} className="inline-flex items-center gap-1.5">
          <span className={it.line ? "w-4 h-0.5 rounded" : "w-2.5 h-2.5 rounded-sm"} style={{ background: it.color }} aria-hidden="true" />
          {it.name}
        </li>
      ))}
    </ul>
  );
}

function MoneyTip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const rows = payload.filter((p) => p.value);
  return (
    <div className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-lg shadow-lg px-3 py-2 text-xs">
      <div className="font-semibold text-[var(--color-text)] mb-1">{label}</div>
      {rows.map((p) => (
        <div key={p.dataKey} className="flex items-center justify-between gap-4 text-[var(--color-text)]">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-sm" style={{ background: p.color || p.stroke }} />{p.name}
          </span>
          <span className="tabular-nums font-semibold">{inrFull(p.value)}</span>
        </div>
      ))}
    </div>
  );
}

function TrendChart({ data, divisions }) {
  const shown = DIVS.filter((dv) => divisions.includes(dv) && data.some((r) => r[dv]));
  return (
    <>
      <Legend items={[...shown.map((dv) => ({ name: `Booked · ${dv}`, color: DIVISION_COLORS[dv] })),
        { name: "Collected", color: LINE, line: true }]} />
      <div className="h-[260px] sm:h-[300px] mt-2" data-testid="pulse-trend-chart">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap="22%">
            <CartesianGrid vertical={false} stroke="var(--color-border)" />
            <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--color-text-muted)" }} interval="preserveStartEnd" />
            <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} width={56} tick={{ fontSize: 11, fill: "var(--color-text-muted)" }} />
            <Tooltip content={<MoneyTip />} cursor={{ fill: "var(--color-surface-muted)" }} />
            {shown.map((dv, i) => (
              <Bar key={dv} dataKey={dv} name={`Booked · ${dv}`} stackId="b" fill={DIVISION_COLORS[dv]}
                   stroke="var(--color-surface)" strokeWidth={2} radius={i === shown.length - 1 ? [4, 4, 0, 0] : 0} />
            ))}
            <Line type="monotone" dataKey="collected" name="Collected" stroke={LINE} strokeWidth={2}
                  dot={{ r: 4, strokeWidth: 2, stroke: "var(--color-surface)", fill: LINE }} activeDot={{ r: 5 }} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}

function DivisionCard({ d }) {
  const rate = d.rate ?? 0;
  return (
    <div className={`${card} p-4 flex flex-col gap-3 border-t-4`} style={{ borderTopColor: DIVISION_COLORS[d.name] }}
         data-testid={`pulse-division-${d.name}`}>
      <div className="flex items-center justify-between gap-2 min-h-[32px]">
        <div className="min-w-0">
          <div className="font-heading font-bold text-[var(--color-text)] truncate">{DIV_LABEL[d.name] || d.name}</div>
          <div className="text-xs text-[var(--color-text-muted)]">{d.orders} orders this financial year</div>
        </div>
        {d.name !== "Other" && <DivisionLogo division={d.name} className="h-8 max-w-[96px]" />}
      </div>
      <dl className="grid grid-cols-3 gap-2 text-center">
        {[["Booked", d.booked], ["Collected", d.collected], ["To collect", d.owing]].map(([l, v]) => (
          <div key={l} className="rounded-[var(--radius-md)] bg-[var(--color-surface-muted)] py-2 px-1 min-w-0">
            <dt className="text-[10px] uppercase tracking-wide text-[var(--color-text-muted)] font-semibold">{l}</dt>
            <dd className="font-heading font-bold text-[15px] tabular-nums text-[var(--color-text)] truncate">{inr(v)}</dd>
          </div>
        ))}
      </dl>
      <div>
        <div className="flex justify-between text-xs text-[var(--color-text-muted)] mb-1">
          <span>Collected against booked</span><span className="font-semibold text-[var(--color-text)]">{d.rate === null ? "—" : `${rate}%`}</span>
        </div>
        <div className="h-2 rounded-full bg-[var(--color-surface-muted)] overflow-hidden" role="progressbar" aria-valuenow={rate} aria-valuemin={0} aria-valuemax={100}>
          <div className="h-full rounded-full" style={{ width: `${Math.min(rate, 100)}%`, background: DIVISION_COLORS[d.name] }} />
        </div>
      </div>
    </div>
  );
}

function AgeingChart({ rows, divisions }) {
  const shown = DIVS.filter((dv) => divisions.includes(dv) && rows.some((r) => r[dv]));
  return (
    <>
      <Legend items={shown.map((dv) => ({ name: dv, color: DIVISION_COLORS[dv] }))} />
      <div className="h-[220px] mt-2" data-testid="pulse-ageing-chart">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 12, bottom: 0, left: 0 }} barCategoryGap="28%">
            <CartesianGrid horizontal={false} stroke="var(--color-border)" />
            <XAxis type="number" tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--color-text-muted)" }} />
            <YAxis type="category" dataKey="name" width={92} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--color-text-muted)" }} />
            <Tooltip content={<MoneyTip />} cursor={{ fill: "var(--color-surface-muted)" }} />
            {shown.map((dv, i) => (
              <Bar key={dv} dataKey={dv} name={dv} stackId="a" fill={DIVISION_COLORS[dv]} stroke="var(--color-surface)" strokeWidth={2}
                   radius={i === shown.length - 1 ? [0, 4, 4, 0] : 0} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}

function Funnel({ steps }) {
  const top = Math.max(1, ...steps.map((s) => s.value));
  return (
    <ol className="flex flex-col gap-2.5" data-testid="pulse-funnel">
      {steps.map((s, i) => (
        <li key={s.name} className="grid grid-cols-[88px_1fr_auto] items-center gap-2 text-sm">
          <span className="text-[var(--color-text-muted)] text-xs font-medium">{s.name}</span>
          <span className="h-7 rounded-md bg-[var(--color-surface-muted)] overflow-hidden">
            <span className="block h-full rounded-md" style={{ width: `${Math.max(2, (s.value / top) * 100)}%`,
              background: "var(--color-primary)", opacity: 1 - i * 0.14 }} />
          </span>
          <span className="tabular-nums font-semibold text-[var(--color-text)] w-[86px] text-right">
            {s.value.toLocaleString("en-IN")}
            {s.rate !== undefined && s.rate !== null && <span className="block text-[10px] font-medium text-[var(--color-text-muted)]">{s.rate}% of step before</span>}
          </span>
        </li>
      ))}
    </ol>
  );
}

const MODE_SLOTS = ["#2a78d6", "#eb6834", "#1baf7a", "#f2a600", "#ee7fac", "#8f62d9"];

function ModeDonut({ rows }) {
  const total = rows.reduce((a, r) => a + r.value, 0);
  if (!total) return <p className="text-sm text-[var(--color-text-muted)] py-8 text-center">No receipts yet this year.</p>;
  return (
    <div className="flex items-center gap-4 flex-wrap">
      <div className="w-[140px] h-[140px] relative shrink-0">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={rows} dataKey="value" nameKey="name" innerRadius={44} outerRadius={66} stroke="var(--color-surface)" strokeWidth={2} isAnimationActive={false}>
              {rows.map((r, i) => <Cell key={r.name} fill={MODE_SLOTS[i % MODE_SLOTS.length]} />)}
            </Pie>
            <Tooltip formatter={(v) => inrFull(v)} />
          </PieChart>
        </ResponsiveContainer>
        <div className="absolute inset-0 grid place-items-center pointer-events-none text-center">
          <span className="font-heading font-bold text-sm tabular-nums">{inr(total)}</span>
        </div>
      </div>
      <ul className="flex-1 min-w-[140px] text-sm flex flex-col gap-1">
        {rows.map((r, i) => (
          <li key={r.name} className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 min-w-0"><span className="w-2.5 h-2.5 rounded-sm shrink-0" style={{ background: MODE_SLOTS[i % MODE_SLOTS.length] }} />
              <span className="truncate">{r.name === "Other" ? "Direct settlement" : r.name}</span></span>
            <span className="tabular-nums text-[var(--color-text-muted)]">{inr(r.value)} · {Math.round((r.value / total) * 100)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Skeleton() {
  return (
    <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3" aria-busy="true" aria-label="Loading">
      {Array.from({ length: 6 }).map((_, i) => <div key={i} className={`${card} h-[108px] animate-pulse`} />)}
    </div>
  );
}

export default function BusinessPulse({ tabs } = {}) {
  const canOpen = useCanOpen();
  const canOpenSales = canOpen("/sales");
  const [division, setDivision] = usePersistedState("pulse.division", "");
  const [d, setD] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    setError(false);
    const q = division ? `?division=${encodeURIComponent(division)}` : "";
    return api.get(`/analytics/pulse${q}`, { skipCache: true })
      .then(({ data }) => setD(data)).catch(() => setError(true)).finally(() => setLoading(false));
  }, [division]);
  useEffect(() => { load(); }, [load]);

  const divisions = useMemo(() => (division ? [division] : DIVS), [division]);
  const moneyCell = (v) => inrFull(v);

  return (
    <div className="flex flex-col gap-4 sm:gap-5 pulse-page" data-testid="business-pulse">
      {tabs || <DashboardTabs />}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-3">
        <div>
          <div className="text-xs font-semibold text-[var(--color-primary)] mb-1">MADIO Group · live from the CRM</div>
          <h1 className="font-heading text-2xl sm:text-[28px] font-extrabold tracking-tight text-[var(--color-text)]">Sales &amp; collections</h1>
          <p className="text-sm text-[var(--color-text-muted)] mt-1">
            What each division booked, what came in and who still owes{d?.today ? `, as of ${fmtDate(d.today)}` : ""}.
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <div className="inline-flex bg-[var(--color-surface-muted)] border border-[var(--color-border)] rounded-full p-0.5 overflow-x-auto max-w-full" role="group" aria-label="Division">
            {FILTERS.map(([id, label]) => (
              <button key={id || "all"} type="button" onClick={() => setDivision(id)} aria-pressed={division === id}
                      data-testid={`pulse-filter-${id || "all"}`}
                      className={`px-3 py-1.5 text-sm rounded-full whitespace-nowrap font-semibold transition ${
                        division === id ? "bg-[var(--color-primary)] text-[var(--color-on-primary,#fff)] shadow-sm" : "text-[var(--color-text-muted)] hover:text-[var(--color-text)]"}`}>
                {label}
              </button>
            ))}
          </div>
          <button type="button" onClick={load} className="p-2 rounded-full border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                  aria-label="Refresh" title="Refresh">
            <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
          </button>
        </div>
      </div>

      {d?.cash_hidden && (
        <p className="inline-flex items-center gap-2 text-xs text-[var(--color-text-muted)] bg-[var(--color-surface-muted)] border border-[var(--color-border)] rounded-full px-3 py-1.5 self-start"
           data-testid="pulse-cash-hidden">
          <EyeOff size={14} aria-hidden="true" /> Direct settlement (cash) receipts are not shown in these figures.
        </p>
      )}

      <DivisionMetrics />

      {error && <ErrorState onRetry={load} />}
      {!d && loading && <Skeleton />}
      {d && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3">
            {d.kpis.map((k) => <Tile key={k.key} k={k} />)}
          </div>

          <Panel title="Booked and collected, month by month" subtitle="Last 12 months · orders booked by division, money received as the line"
                 testid="pulse-trend"
                 table={{ columns: [{ key: "label", label: "Month" }, { key: "booked", label: "Booked", num: true, render: moneyCell },
                   { key: "orders", label: "Orders", num: true }, { key: "collected", label: "Collected", num: true, render: moneyCell }], rows: d.trend }}>
            <TrendChart data={d.trend} divisions={divisions} />
          </Panel>

          <div className={`grid gap-3 ${division ? "grid-cols-1 md:grid-cols-2" : "grid-cols-1 md:grid-cols-3"}`}>
            {d.divisions.filter((x) => (!division || x.name === division) && (x.name !== "Other" || x.booked || x.owing))
              .map((x) => <DivisionCard key={x.name} d={x} />)}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 sm:gap-4">
            <Panel title="Money to collect, by age" subtitle="Order balances by days since the order"
                   testid="pulse-ageing"
                   table={{ columns: [{ key: "name", label: "Age" }, { key: "orders", label: "Orders", num: true },
                     { key: "value", label: "To collect", num: true, render: moneyCell }], rows: d.ageing }}>
              <AgeingChart rows={d.ageing} divisions={divisions} />
            </Panel>
            <Panel title="Walk-in to paid, this financial year" subtitle={`Since ${fmtDate(d.fy_start)}`} testid="pulse-funnel-panel">
              <Funnel steps={d.funnel} />
            </Panel>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 sm:gap-4">
            <Panel title="Customers who owe the most" subtitle="Open order balances, largest first" testid="pulse-owing">
              {!d.top_owing.length ? <p className="text-sm text-[var(--color-text-muted)] py-6 text-center">Nothing to collect. Every order is paid.</p> : (
                <ul className="flex flex-col divide-y divide-[var(--color-border)]">
                  {d.top_owing.map((r) => (
                    <li key={r.id}>
                      {(() => {
                        const row = (<>
                        <span className="w-1.5 h-8 rounded-full shrink-0" style={{ background: DIVISION_COLORS[r.division] }} aria-hidden="true" />
                        <span className="min-w-0 flex-1">
                          <span className="block text-sm font-semibold text-[var(--color-text)] truncate">{r.customer}</span>
                          <span className="block text-[11px] text-[var(--color-text-muted)]">{r.order_no || "Order"} · {r.division} · {r.days} days</span>
                        </span>
                        <span className="text-sm font-bold tabular-nums text-[var(--color-text)]">{inr(r.balance)}</span>
                      </>);
                        return canOpenSales
                          ? <Link to={`/sales/${r.id}`} className="flex items-center gap-3 py-2 hover:bg-[var(--color-surface-muted)] rounded-md px-1 -mx-1">{row}</Link>
                          : <div className="flex items-center gap-3 py-2">{row}</div>;
                      })()}
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
            <Panel title="How money came in" subtitle="Receipts this financial year, by mode" testid="pulse-modes">
              <ModeDonut rows={d.by_mode} />
            </Panel>
            <Panel title="Latest receipts" subtitle="Newest first" testid="pulse-receipts">
              {!d.recent_receipts.length ? <p className="text-sm text-[var(--color-text-muted)] py-6 text-center">No receipts yet.</p> : (
                <ul className="flex flex-col divide-y divide-[var(--color-border)]">
                  {d.recent_receipts.map((r) => {
                    const row = (
                      <>
                        <span className="min-w-0 flex-1">
                          <span className="block text-sm font-semibold text-[var(--color-text)] truncate">{r.customer}</span>
                          <span className="block text-[11px] text-[var(--color-text-muted)]">{fmtDate(r.date)} · {r.division}{r.mode ? ` · ${r.mode === "Other" ? "Direct settlement" : r.mode}` : ""}</span>
                        </span>
                        <span className="text-sm font-bold tabular-nums text-[var(--color-success)]">+{inr(r.amount)}</span>
                      </>
                    );
                    return (
                      <li key={r.id}>
                        {r.sale_id && canOpenSales
                          ? <Link to={`/sales/${r.sale_id}`} className="flex items-center gap-3 py-2 hover:bg-[var(--color-surface-muted)] rounded-md px-1 -mx-1">{row}</Link>
                          : <div className="flex items-center gap-3 py-2">{row}</div>}
                      </li>
                    );
                  })}
                </ul>
              )}
            </Panel>
          </div>
          <p className="text-[11px] text-[var(--color-text-muted)]">
            {d.scope === "all" ? "Every record in your company." : "Only the records your role lets you see."} Figures include GST, as on the order. Financial year from {fmtDate(d.fy_start)}.
          </p>
        </>
      )}
    </div>
  );
}
