import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import DashboardTabs from "@/components/home/DashboardTabs";
import { ResponsiveContainer, PieChart, Pie, Cell, Tooltip } from "recharts";
import { ExternalLink, Filter, RefreshCw, X } from "lucide-react";
import { MetricTiles, Funnel, Trend, PeopleScorecard, DivisionBreakdown } from "@/components/dashboards/Scorecard";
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
 * Above the donuts sits the scorecard (components/dashboards/Scorecard.jsx): metrics, funnel, trend and a row per
 * person, each number opening its records (GET /dashboard/charts/metric). A drill panel can also filter the whole
 * dashboard by what was clicked (division, visitor type, person), as a Lightning dashboard filter does.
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

const SECTION_OF = Object.fromEntries(SECTIONS.map((s) => [s.key, s]));
const KIND_SECTION = { lead: "leads", visitor: "visitors", quote: "quotes", sale: "sales" };
const LIST_OF = { visitors: "/visitors", leads: "/leads", quotes: "/quotes", followups: "/follow-ups", sales: "/sales" };
const LIST_LABEL = { visitors: "walk-ins", leads: "leads", quotes: "quotations", followups: "follow-ups", sales: "sales orders" };

/** Where a drill-down row opens: its record page; a walk-in opens the lead it became, if any. */
const recordLink = (r, fallbackKey) => {
  const key = KIND_SECTION[r.kind] || fallbackKey;
  if (key === "visitors") return r.lead_id ? `/leads/${r.lead_id}` : null;
  return SECTION_OF[key]?.record ? SECTION_OF[key].record(r) : null;
};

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

/** The records behind a wedge, metric, bar or scorecard cell, in a side panel (the dashboard's "view report"). */
function DrillPanel({ drill, onClose }) {
  if (!drill) return null;
  const { title, heading, money, objectKey, data, loading, error, filter } = drill;
  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label={`${heading} records`}>
      <button type="button" className="absolute inset-0 bg-black/30" aria-label="Close" onClick={onClose} />
      <div className="relative w-full sm:max-w-lg h-full bg-[var(--color-surface)] shadow-xl flex flex-col" data-testid="chart-drill">
        <div className="p-4 border-b border-[var(--color-border)] flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <div className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">{title}</div>
            <h2 className="font-heading font-semibold text-[var(--color-navy)] truncate">{heading}</h2>
            {data && <div className="text-xs text-[var(--color-text-muted)]">{data.count} record{data.count === 1 ? "" : "s"}{money ? ` · ${inrFull(data.total)}` : ""}</div>}
            {filter && (
              <button type="button" onClick={filter.apply} data-testid="drill-filter"
                      className="mt-2 inline-flex items-center gap-1 text-xs font-medium px-2 py-1 rounded-md border border-[var(--color-border)] hover:bg-[var(--color-surface-muted)]">
                <Filter size={12} aria-hidden /> {filter.label}
              </button>
            )}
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
                const to = recordLink(r, objectKey);
                const showMoney = (KIND_SECTION[r.kind] || objectKey) === "sales" || SECTION_OF[KIND_SECTION[r.kind] || objectKey]?.money;
                const body = (
                  <>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium truncate flex-1">{r.number ? `${r.number} · ` : ""}{r.name || "—"}</span>
                      <StageBadge stage={r.stage} />
                    </div>
                    <div className="text-xs text-[var(--color-text-muted)] truncate mt-0.5">
                      {[r.date && fmtDate(r.date), r.division, r.owner, r.type, showMoney && r.value ? inr(r.value) : ""].filter(Boolean).join(" · ")}
                    </div>
                  </>
                );
                return (
                  <li key={`${r.kind || objectKey}-${r.id}`}>
                    {to ? <Link to={to} className="block px-4 py-2.5 hover:bg-[var(--color-surface-muted)]">{body}</Link>
                      : <div className="px-4 py-2.5">{body}</div>}
                  </li>
                );
              })}
            </ul>
          )}
          {data?.more && <p className="p-4 text-xs text-[var(--color-text-muted)]">Showing the newest {data.rows.length}. Narrow the filters to see the rest.</p>}
        </div>
        {LIST_OF[objectKey] && (
          <div className="p-3 border-t border-[var(--color-border)]">
            <Link to={LIST_OF[objectKey]} className="inline-flex items-center gap-1 text-sm text-[var(--color-primary)] hover:underline">
              Open the {LIST_LABEL[objectKey]} list <ExternalLink size={13} />
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}

/** The filters in force, as removable chips (a Lightning dashboard's filter pills). */
function ActiveFilters({ chips, onClearAll }) {
  if (!chips.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="dash-chips">
      {chips.map((c) => (
        <span key={c.key} className="inline-flex items-center gap-1 pl-2.5 pr-1 py-0.5 rounded-full bg-[var(--color-surface)] border border-[var(--color-border)] text-xs">
          <span className="text-[var(--color-text-muted)]">{c.label}:</span> <b className="font-medium">{c.value}</b>
          <button type="button" onClick={c.clear} aria-label={`Remove ${c.label} filter`} className="w-5 h-5 grid place-items-center rounded-full hover:bg-[var(--color-surface-muted)]"><X size={12} /></button>
        </span>
      ))}
      {chips.length > 1 && <button type="button" onClick={onClearAll} className="text-xs text-[var(--color-primary)] hover:underline">Clear all</button>}
    </div>
  );
}

export default function SalesDashboards({ tabs } = {}) {
  const [period, setPeriod] = usePersistedState("dashboards.period", "month");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [division, setDivision] = usePersistedState("dashboards.division", "");
  const [state, setState] = usePersistedState("dashboards.state", "all");
  const [who, setWho] = usePersistedState("dashboards.who", "all");
  const [measure, setMeasure] = usePersistedState("dashboards.measure", "count");
  const [visitType, setVisitType] = usePersistedState("dashboards.visitType", "");
  const [d, setD] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [drill, setDrill] = useState(null);

  const query = useMemo(() => {
    const p = new URLSearchParams({ period, state, who });
    if (division) p.set("division", division);
    if (visitType) p.set("visit_type", visitType);
    if (period === "custom") { if (from) p.set("date_from", from); if (to) p.set("date_to", to); }
    return p.toString();
  }, [period, state, who, division, visitType, from, to]);

  const load = useCallback(() => {
    setLoading(true);
    setError(false);
    return api.get(`/dashboard/charts?${query}`, { skipCache: true })
      .then(({ data }) => setD(data)).catch(() => setError(true)).finally(() => setLoading(false));
  }, [query]);
  useEffect(() => { load(); }, [load]);

  const open = (base, url) => {
    setDrill({ ...base, loading: true });
    api.get(url, { skipCache: true })
      .then(({ data }) => setDrill((x) => (x && x.url === url ? { ...x, data, loading: false } : x)))
      .catch(() => setDrill((x) => (x && x.url === url ? { ...x, error: true, loading: false } : x)));
  };
  const typeKeyOf = (label) => (d?.visit_types || []).find((t) => t.label === label)?.key;
  // "Filter the dashboard by this" for a slice: division, visitor type, or a person where the Role may pick one.
  const sliceFilter = (chart, slice) => {
    const close = () => setDrill(null);
    if (slice.label === "Others") return null;
    if (chart.group === "division" && slice.label !== "No division") {
      return { label: `Show only ${slice.label}`, apply: () => { setDivision(slice.label); close(); } };
    }
    if (chart.group === "type" && typeKeyOf(slice.label)) {
      return { label: `Show only ${slice.label}`, apply: () => { setVisitType(typeKeyOf(slice.label)); close(); } };
    }
    if (chart.group === "owner" && d?.can_pick && slice.label !== "Unassigned") {
      return { label: `Show only ${slice.label}`, apply: () => { setWho(slice.label); close(); } };
    }
    return null;
  };
  const pick = (section) => (chart, slice) => {
    if (!slice?.label) return;
    const p = new URLSearchParams(query);
    p.set("object", section.key); p.set("group", chart.group); p.set("value", slice.label);
    const url = `/dashboard/charts/records?${p.toString()}`;
    open({ url, title: chart.title, heading: slice.label, money: section.money, objectKey: section.key,
      filter: sliceFilter(chart, slice) }, url);
  };
  const pickMetric = ({ metric, person, division: div, from: a, to: b, title }) => {
    const p = new URLSearchParams(query);
    p.set("metric", metric);
    if (div) p.set("division", div);
    if (person) p.set("person", person);
    if (a) p.set("day_from", a);
    if (b) p.set("day_to", b);
    const m = (d?.scorecard?.metrics || []).find((x) => x.key === metric);
    const url = `/dashboard/charts/metric?${p.toString()}`;
    const objectKey = m?.object || (metric.startsWith("walkins") ? "visitors" : metric.startsWith("sales") ? "sales" : "leads");
    open({ url, title: person ? "Scorecard by person" : "Scorecard", heading: title || m?.label || metric,
      money: objectKey === "quotes" || objectKey === "sales", objectKey,
      filter: person && d?.can_pick && person !== "Unassigned" ? { label: `Show only ${person}`, apply: () => { setWho(person); setDrill(null); } } : null }, url);
  };

  const divisions = d?.divisions || [];
  const periodLabel = PERIODS.find(([k]) => k === period)?.[1] || "";
  const typeLabel = (d?.visit_types || []).find((t) => t.key === visitType)?.label || visitType;
  const chips = [
    division && { key: "division", label: "Division", value: division, clear: () => setDivision("") },
    visitType && { key: "type", label: "Visitor type", value: typeLabel, clear: () => setVisitType("") },
    state !== "all" && { key: "state", label: "Status", value: STATES.find(([k]) => k === state)?.[1] || state, clear: () => setState("all") },
    who !== "all" && { key: "who", label: "Person handling", value: who === "me" ? "Mine" : who === "team" ? "My team" : who, clear: () => setWho("all") },
  ].filter(Boolean);
  const clearAll = () => { setDivision(""); setVisitType(""); setState("all"); setWho("all"); };
  const sc = d?.scorecard;

  return (
    <div className="min-h-screen bg-[var(--color-bg)]" data-testid="sales-dashboards">
      <div className="p-4 md:p-6 max-w-[1440px] mx-auto space-y-5">
        <PageHeader eyebrow="DASHBOARD" title="Sales dashboards"
          subtitle="Walk-ins, leads, quotations and follow-ups. Click any number, bar or slice to see its records."
          actions={(
            <div className="flex items-center gap-2">
              <SecondaryButton onClick={load} disabled={loading} aria-label="Refresh"><RefreshCw size={14} className={loading ? "animate-spin" : ""} /></SecondaryButton>
            </div>
          )} />
        {tabs || <DashboardTabs />}

        <div className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] p-3 grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-3 items-end"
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
          <Select label="Visitor type" value={visitType} onChange={setVisitType} testid="dash-type">
            <option value="">All visitor types</option>
            {(d?.visit_types || []).map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
            {visitType && !(d?.visit_types || []).some((t) => t.key === visitType) && <option value={visitType}>{visitType}</option>}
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

        <ActiveFilters chips={chips} onClearAll={clearAll} />

        {error ? <ErrorState title="Couldn't load the dashboards" onRetry={load} /> : !d ? (
          <p className="text-sm text-[var(--color-text-muted)]">Loading…</p>
        ) : (
          <>
          {sc && (
            <section className="space-y-3" data-testid="dash-scorecard">
              <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                <h2 className="font-heading font-semibold text-lg text-[var(--color-navy)]">Scorecard</h2>
                {d.partner && <span className="text-[11px] font-semibold uppercase tracking-wide px-2 py-0.5 rounded-full bg-[var(--color-primary)] text-white" data-testid="partner-badge" title="Partner analytics: the whole company, read-only">Partner view · whole company</span>}
                <span className="text-xs text-[var(--color-text-muted)]">{periodLabel}{visitType ? ` · ${typeLabel} and the leads and quotations made from them` : ""}{state !== "all" ? " · the status filter applies to the charts below" : ""}</span>
              </div>
              <MetricTiles metrics={sc.metrics} onPick={pickMetric} />
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                <Funnel steps={sc.funnel} onPick={pickMetric} />
                <Trend trend={sc.trend} onPick={pickMetric} />
                {sc.divisions && <DivisionBreakdown rows={sc.divisions} onPick={pickMetric} onFilterDivision={(v) => setDivision(v === "No division" ? "" : v)} />}
                <PeopleScorecard people={sc.people} canPick={d.can_pick} onPick={pickMetric} onFilterPerson={setWho} />
              </div>
            </section>
          )}
          {SECTIONS.filter((s) => d.objects[s.key]).map((s) => {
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
          })}
          </>
        )}
      </div>
      <DrillPanel drill={drill} onClose={() => setDrill(null)} />
    </div>
  );
}
