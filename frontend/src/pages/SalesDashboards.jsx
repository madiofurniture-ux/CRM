import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ResponsiveContainer, PieChart, Pie, Cell, Tooltip } from "recharts";
import { ExternalLink, RefreshCw, X } from "lucide-react";
import api from "@/lib/api";
import { inr, inrFull, fmtDate } from "@/lib/format";
import PageHeader from "@/components/PageHeader";
import SecondaryButton from "@/components/SecondaryButton";
import ErrorState from "@/components/ErrorState";
import StageBadge from "@/components/StageBadge";
import usePersistedState from "@/hooks/usePersistedState";

/**
 * Sales dashboards (docs/SALES_DASHBOARDS.md): a Lightning dashboard of donut charts for leads, walk-ins and
 * quotations, each by division, by the person handling it and by its current status (walk-ins also by visitor
 * type). One filter bar scopes every component; clicking a wedge or a legend row opens the records behind it, as a
 * Salesforce dashboard opens its source report. Figures come from GET /dashboard/charts, within the person's Role.
 *
 * Chart rules (dataviz skill, as Analytics.jsx): categorical slots in a fixed order, "Others" always grey, a 2px
 * surface-coloured gap between wedges, the total in the hole, and every slice also written out in the legend (count,
 * share, value) so colour is never the only signal.
 */
const SLOTS = ["#2a78d6", "#eb6834", "#1baf7a", "#f2a600", "#ee7fac", "#008a17", "#8f62d9", "#00a3b4"];
const OTHERS_COLOR = "#a3a3a3";
const PERIODS = [["all", "All time"], ["today", "Today"], ["week", "This week"], ["month", "This month"],
  ["quarter", "This quarter"], ["year", "This financial year"], ["custom", "Custom range"]];
const STATES = [["all", "All statuses"], ["open", "Open"], ["won", "Won / converted"], ["lost", "Lost"]];
const SECTIONS = [
  { key: "leads", color: "#F88962", list: "/leads", record: (r) => `/leads/${r.id}`, money: true },
  { key: "visitors", color: "#F88962", list: "/visitors", record: null, money: false },
  { key: "quotes", color: "#FCB95B", list: "/quotes", record: (r) => `/quotes/${r.id}`, money: true },
];

const colorOf = (s, i) => (s.label === "Others" ? OTHERS_COLOR : SLOTS[i % SLOTS.length]);
const pct = (n, total) => (total ? `${Math.round((n / total) * 100)}%` : "0%");

function Select({ value, onChange, label, testid, children }) {
  return (
    <label className="flex flex-col gap-0.5 text-[11px] font-medium text-[var(--color-text-muted)] min-w-0">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} data-testid={testid}
              className="px-2 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm text-[var(--color-text)] min-w-0">
        {children}
      </select>
    </label>
  );
}

/** One dashboard component: a donut with its total in the hole and a legend that is also the click-through. */
function Donut({ chart, measure, money, onPick }) {
  const useValue = measure === "value" && money;
  const slices = chart.slices.map((s, i) => ({ ...s, amount: useValue ? s.value : s.count, fill: colorOf(s, i) }))
    .filter((s) => s.amount > 0);
  const total = slices.reduce((a, s) => a + s.amount, 0);
  const show = (n) => (useValue ? inr(n) : String(n));
  return (
    <div className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] shadow-[var(--shadow-card)] p-4 flex flex-col min-w-0"
         data-testid={`chart-${chart.group}`}>
      <h3 className="font-heading font-semibold text-sm text-[var(--color-navy)]">{chart.title}</h3>
      <p className="text-[11px] text-[var(--color-text-muted)] mb-2">{useValue ? "Value" : "Record count"} by {chart.group_label.toLowerCase()}</p>
      {!slices.length ? (
        <p className="text-sm text-[var(--color-text-muted)] py-10 text-center">No records for these filters.</p>
      ) : (
        <>
          <div className="relative h-44">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={slices} dataKey="amount" nameKey="label" innerRadius="58%" outerRadius="92%" paddingAngle={0}
                     stroke="var(--color-surface)" strokeWidth={2} isAnimationActive={false}
                     onClick={(s) => onPick(chart, s?.payload || s)} className="cursor-pointer">
                  {slices.map((s) => <Cell key={s.label} fill={s.fill} />)}
                </Pie>
                <Tooltip formatter={(v, n) => [useValue ? inrFull(v) : `${v} (${pct(v, total)})`, n]} />
              </PieChart>
            </ResponsiveContainer>
            <div className="absolute inset-0 grid place-items-center pointer-events-none">
              <div className="text-center">
                <div className="text-lg font-semibold tabular-nums text-[var(--color-text)]">{show(total)}</div>
                <div className="text-[10px] uppercase tracking-wide text-[var(--color-text-muted)]">Total</div>
              </div>
            </div>
          </div>
          <ul className="mt-3 space-y-1" data-testid={`legend-${chart.group}`}>
            {slices.map((s) => (
              <li key={s.label}>
                <button type="button" onClick={() => onPick(chart, s)}
                        className="w-full flex items-center gap-2 text-left text-xs rounded px-1.5 py-1 hover:bg-[var(--color-surface-muted)]"
                        title={`See the ${s.label} records`}>
                  <span className="w-2.5 h-2.5 rounded-sm shrink-0" style={{ background: s.fill }} aria-hidden />
                  <span className="truncate flex-1">{s.label}</span>
                  <span className="tabular-nums text-[var(--color-text-muted)]">{pct(s.amount, total)}</span>
                  <span className="tabular-nums font-medium w-16 text-right">{show(s.amount)}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

/** The records behind a wedge, in a side panel (the dashboard's "view report"). */
function DrillPanel({ drill, section, onClose }) {
  if (!drill) return null;
  const { chart, slice, data, loading, error } = drill;
  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label={`${slice.label} records`}>
      <button type="button" className="absolute inset-0 bg-black/30" aria-label="Close" onClick={onClose} />
      <div className="relative w-full sm:max-w-lg h-full bg-[var(--color-surface)] shadow-xl flex flex-col" data-testid="chart-drill">
        <div className="p-4 border-b border-[var(--color-border)] flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <div className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">{chart.title}</div>
            <h2 className="font-heading font-semibold text-[var(--color-navy)] truncate">{slice.label}</h2>
            {data && <div className="text-xs text-[var(--color-text-muted)]">{data.count} record{data.count === 1 ? "" : "s"}{section.money ? ` · ${inrFull(data.total)}` : ""}</div>}
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="w-8 h-8 grid place-items-center rounded-lg border border-[var(--color-border)]"><X size={16} /></button>
        </div>
        <div className="flex-1 overflow-y-auto">
          {loading && <p className="p-4 text-sm text-[var(--color-text-muted)]">Loading…</p>}
          {error && <p className="p-4 text-sm text-red-600">Couldn't load these records.</p>}
          {data && !data.rows.length && <p className="p-4 text-sm text-[var(--color-text-muted)]">No records.</p>}
          {data && data.rows.length > 0 && (
            <ul className="divide-y divide-[var(--color-border)]">
              {data.rows.map((r) => {
                const body = (
                  <>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium truncate flex-1">{r.number ? `${r.number} · ` : ""}{r.name || "—"}</span>
                      <StageBadge stage={r.stage} />
                    </div>
                    <div className="text-xs text-[var(--color-text-muted)] truncate mt-0.5">
                      {[r.date && fmtDate(r.date), r.division, r.owner, r.type, section.money && r.value ? inr(r.value) : ""].filter(Boolean).join(" · ")}
                    </div>
                  </>
                );
                return (
                  <li key={r.id}>
                    {section.record ? <Link to={section.record(r)} className="block px-4 py-2.5 hover:bg-[var(--color-surface-muted)]">{body}</Link>
                      : <div className="px-4 py-2.5">{body}</div>}
                  </li>
                );
              })}
            </ul>
          )}
          {data?.more && <p className="p-4 text-xs text-[var(--color-text-muted)]">Showing the newest {data.rows.length}. Narrow the filters to see the rest.</p>}
        </div>
        <div className="p-3 border-t border-[var(--color-border)]">
          <Link to={section.list} className="inline-flex items-center gap-1 text-sm text-[var(--color-primary)] hover:underline">
            Open the {data?.object === "visitors" ? "walk-ins" : data?.object || ""} list <ExternalLink size={13} />
          </Link>
        </div>
      </div>
    </div>
  );
}

export default function SalesDashboards() {
  const [period, setPeriod] = usePersistedState("dashboards.period", "month");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [division, setDivision] = usePersistedState("dashboards.division", "");
  const [state, setState] = usePersistedState("dashboards.state", "all");
  const [who, setWho] = usePersistedState("dashboards.who", "all");
  const [measure, setMeasure] = usePersistedState("dashboards.measure", "count");
  const [d, setD] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [drill, setDrill] = useState(null);

  const query = useMemo(() => {
    const p = new URLSearchParams({ period, state, who });
    if (division) p.set("division", division);
    if (period === "custom") { if (from) p.set("date_from", from); if (to) p.set("date_to", to); }
    return p.toString();
  }, [period, state, who, division, from, to]);

  const load = useCallback(() => {
    setLoading(true);
    setError(false);
    return api.get(`/dashboard/charts?${query}`, { skipCache: true })
      .then(({ data }) => setD(data)).catch(() => setError(true)).finally(() => setLoading(false));
  }, [query]);
  useEffect(() => { load(); }, [load]);

  const pick = (section) => (chart, slice) => {
    if (!slice?.label) return;
    const p = new URLSearchParams(query);
    p.set("object", section.key); p.set("group", chart.group); p.set("value", slice.label);
    setDrill({ section, chart, slice, loading: true });
    api.get(`/dashboard/charts/records?${p.toString()}`, { skipCache: true })
      .then(({ data }) => setDrill((x) => (x && x.slice === slice ? { ...x, data, loading: false } : x)))
      .catch(() => setDrill((x) => (x && x.slice === slice ? { ...x, error: true, loading: false } : x)));
  };

  const divisions = d?.divisions || [];
  const periodLabel = PERIODS.find(([k]) => k === period)?.[1] || "";

  return (
    <div className="min-h-screen bg-[var(--color-bg)]" data-testid="sales-dashboards">
      <div className="p-4 md:p-6 max-w-[1440px] mx-auto space-y-5">
        <PageHeader eyebrow="DASHBOARD" title="Sales dashboards"
          subtitle="Leads, walk-ins and quotations by division, person handling and status. Click any slice to see its records."
          actions={(
            <div className="flex items-center gap-2">
              <Link to="/sales-dashboard" className="text-xs text-[var(--color-primary)] hover:underline">My sales figures →</Link>
              <SecondaryButton onClick={load} disabled={loading} aria-label="Refresh"><RefreshCw size={14} className={loading ? "animate-spin" : ""} /></SecondaryButton>
            </div>
          )} />

        <div className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] p-3 grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 items-end"
             data-testid="dash-filters">
          <Select label="Date" value={period} onChange={setPeriod} testid="dash-period">
            {PERIODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </Select>
          {period === "custom" && (
            <>
              <label className="flex flex-col gap-0.5 text-[11px] font-medium text-[var(--color-text-muted)]">From
                <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} className="px-2 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm" />
              </label>
              <label className="flex flex-col gap-0.5 text-[11px] font-medium text-[var(--color-text-muted)]">To
                <input type="date" value={to} onChange={(e) => setTo(e.target.value)} className="px-2 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm" />
              </label>
            </>
          )}
          <Select label="Division" value={division} onChange={setDivision} testid="dash-division">
            <option value="">All divisions</option>
            {divisions.map((v) => <option key={v} value={v}>{v}</option>)}
            {division && !divisions.includes(division) && <option value={division}>{division}</option>}
          </Select>
          <Select label="Status" value={state} onChange={setState} testid="dash-state">
            {STATES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </Select>
          <Select label="Person handling" value={who} onChange={setWho} testid="dash-who">
            <option value="all">Everyone I can see</option>
            <option value="me">Mine</option>
            <option value="team">My team</option>
            {d?.can_pick && (d.people || []).map((n) => <option key={n} value={n}>{n}</option>)}
            {!["all", "me", "team"].includes(who) && !(d?.people || []).includes(who) && <option value={who}>{who}</option>}
          </Select>
          <div className="flex flex-col gap-0.5 text-[11px] font-medium text-[var(--color-text-muted)]">
            Show
            <div className="inline-flex rounded-lg border border-[var(--color-border)] overflow-hidden" role="group" aria-label="Show">
              {[["count", "Count"], ["value", "Value ₹"]].map(([k, l]) => (
                <button key={k} type="button" onClick={() => setMeasure(k)} aria-pressed={measure === k}
                        className={`flex-1 px-3 py-1.5 text-sm ${measure === k ? "bg-[var(--color-primary)] text-white" : "bg-[var(--color-surface)] text-[var(--color-text)]"}`}>{l}</button>
              ))}
            </div>
          </div>
        </div>

        {error ? <ErrorState title="Couldn't load the dashboards" onRetry={load} /> : !d ? (
          <p className="text-sm text-[var(--color-text-muted)]">Loading…</p>
        ) : (
          SECTIONS.filter((s) => d.objects[s.key]).map((s) => {
            const o = d.objects[s.key];
            return (
              <section key={s.key} className="space-y-3" data-testid={`dash-${s.key}`}>
                <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                  <h2 className="font-heading font-semibold text-lg text-[var(--color-navy)] flex items-center gap-2">
                    <span className="w-3 h-3 rounded-sm" style={{ background: s.color }} aria-hidden />{o.label}
                  </h2>
                  <span className="text-sm tabular-nums"><b>{o.count}</b> {periodLabel.toLowerCase()}</span>
                  {s.money && <span className="text-sm tabular-nums text-[var(--color-text-muted)]">worth {inr(o.value)}</span>}
                  <span className="text-xs text-[var(--color-text-muted)]">{o.states.open} open · {o.states.won} won · {o.states.lost} lost</span>
                  <Link to={s.list} className="text-xs text-[var(--color-primary)] hover:underline ml-auto">View list →</Link>
                </div>
                <div className={`grid grid-cols-1 sm:grid-cols-2 ${o.charts.length > 3 ? "xl:grid-cols-4" : "xl:grid-cols-3"} gap-4`}>
                  {o.charts.map((c) => <Donut key={c.group} chart={c} measure={measure} money={s.money} onPick={pick(s)} />)}
                </div>
              </section>
            );
          })
        )}
      </div>
      <DrillPanel drill={drill} section={drill?.section} onClose={() => setDrill(null)} />
    </div>
  );
}
