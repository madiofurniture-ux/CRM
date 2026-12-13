import { useMemo, useState } from "react";
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";
import { ArrowDown, ArrowUp, Filter } from "lucide-react";
import { inr } from "@/lib/format";

/**
 * The interactive top of the Dashboards page (docs/SALES_DASHBOARDS.md "Scorecard"), for promoters and everyone who
 * attends walk-ins: Lightning metric components, the walk-in funnel, a trend chart and a scorecard per person.
 * Every number is a button: `onPick({ metric, person?, from?, to?, title })` opens the records behind it, as a
 * Salesforce dashboard component opens its source report. Figures come from GET /dashboard/charts `scorecard`.
 */
export const SERIES = [
  { key: "visitors", label: "Walk-ins", metric: "walkins", color: "#2a78d6" },
  { key: "leads", label: "Leads", metric: "leads", color: "#eb6834" },
  { key: "quotes", label: "Quotations", metric: "quotes", color: "#1baf7a" },
];
const MONEY_METRICS = new Set(["quotes", "quotes_won", "sales", "sales_balance"]);
const GOOD_WHEN_DOWN = new Set(["followups_overdue"]);

const Card = ({ title, hint, children, testid, className = "" }) => (
  <div className={`bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] shadow-[var(--shadow-card)] p-4 min-w-0 ${className}`}
       data-testid={testid}>
    <h3 className="font-heading font-semibold text-sm text-[var(--color-navy)]">{title}</h3>
    {hint && <p className="text-[11px] text-[var(--color-text-muted)] mb-2">{hint}</p>}
    {children}
  </div>
);

function Change({ m }) {
  if (!m.dated) return <span className="text-[11px] text-[var(--color-text-muted)]">as of today</span>;
  if (m.change === null || m.change === undefined) {
    return <span className="text-[11px] text-[var(--color-text-muted)]">{m.before === null ? "" : `${m.before} before`}</span>;
  }
  const up = m.change > 0;
  const good = GOOD_WHEN_DOWN.has(m.key) ? !up : up;
  const tone = m.change === 0 ? "text-[var(--color-text-muted)]" : good ? "text-emerald-700" : "text-red-700";
  return (
    <span className={`inline-flex items-center gap-0.5 text-[11px] font-medium ${tone}`} title={`${m.before} in the period before`}>
      {m.change !== 0 && (up ? <ArrowUp size={11} aria-hidden /> : <ArrowDown size={11} aria-hidden />)}
      {Math.abs(m.change)}% vs before
    </span>
  );
}

/** Lightning metric components: one number each, against the period before, clickable to its records. */
export function MetricTiles({ metrics, onPick }) {
  if (!metrics?.length) return null;
  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3" data-testid="score-metrics">
      {metrics.map((m) => {
        const money = MONEY_METRICS.has(m.key);
        const alert = m.key === "followups_overdue" && m.count > 0;
        return (
          <button key={m.key} type="button" onClick={() => onPick({ metric: m.key, title: m.label })}
                  data-testid={`metric-${m.key}`}
                  className={`text-left bg-[var(--color-surface)] border rounded-[var(--radius-lg)] shadow-[var(--shadow-card)] p-3 hover:border-[var(--color-primary)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-primary)] min-w-0 ${alert ? "border-red-300" : "border-[var(--color-border)]"}`}
                  title={`See the ${m.label.toLowerCase()}`}>
            <div className="text-[11px] font-medium uppercase tracking-wide text-[var(--color-text-muted)] truncate">{m.label}</div>
            <div className={`text-2xl font-semibold tabular-nums leading-tight ${alert ? "text-red-700" : "text-[var(--color-text)]"}`}>{m.count}</div>
            <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 min-h-[16px]">
              {money && <span className="text-xs tabular-nums text-[var(--color-text)]">{inr(m.value)}</span>}
              {m.collected !== undefined && <span className="text-xs tabular-nums text-[var(--color-text-muted)]">{inr(m.collected)} collected</span>}
              {m.rate !== undefined && m.rate !== null && <span className="text-xs tabular-nums text-[var(--color-text)]">{m.rate}% of walk-ins</span>}
              <Change m={m} />
            </div>
          </button>
        );
      })}
    </div>
  );
}

/** Walk-ins → became leads → quotations → won: bar widths against the first step, each step clickable. */
export function Funnel({ steps, onPick }) {
  const top = Math.max(1, ...(steps || []).map((s) => s.count));
  return (
    <Card title="Walk-in funnel" hint="The period's customer walk-ins (architects on their own left out) and how far they got. Click a step to see its records." testid="score-funnel">
      {!steps?.length ? <p className="text-sm text-[var(--color-text-muted)] py-6 text-center">Nothing to show.</p> : (
        <ol className="space-y-2 mt-1">
          {steps.map((s, i) => (
            <li key={s.key}>
              <button type="button" onClick={() => onPick({ metric: s.key, title: s.label })}
                      className="w-full text-left group" data-testid={`funnel-${s.key}`}>
                <div className="flex items-baseline gap-2 text-xs mb-0.5">
                  <span className="font-medium flex-1 truncate group-hover:underline">{s.label}</span>
                  {s.rate !== undefined && <span className="tabular-nums text-[var(--color-text-muted)]">{s.rate}% of {steps[i - 1].label.toLowerCase()}</span>}
                  <span className="tabular-nums font-semibold w-10 text-right">{s.count}</span>
                </div>
                <div className="h-3 rounded bg-[var(--color-surface-muted)] overflow-hidden">
                  <div className="h-full rounded" style={{ width: `${Math.max(2, (s.count / top) * 100)}%`, background: SERIES[Math.min(i, 2)].color, opacity: 1 - i * 0.12 }} />
                </div>
              </button>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

/** Walk-ins, leads and quotations per day / week / month; a bar opens the records of that series in that bucket. */
export function Trend({ trend, onPick }) {
  const series = SERIES.filter((s) => trend?.series?.includes(s.key));
  const points = trend?.points || [];
  const any = points.some((p) => series.some((s) => p[s.key]));
  return (
    <Card title="Trend" hint="Click a bar to see the records behind it." testid="score-trend" className="lg:col-span-2">
      <ul className="flex flex-wrap gap-3 text-xs mb-1" aria-label="Series">
        {series.map((s) => (
          <li key={s.key} className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm" style={{ background: s.color }} aria-hidden />{s.label}</li>
        ))}
      </ul>
      {!any ? <p className="text-sm text-[var(--color-text-muted)] py-10 text-center">No records for these filters.</p> : (
        <div className="h-48">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={points} margin={{ top: 4, right: 4, left: -24, bottom: 0 }} barGap={1}>
              <CartesianGrid vertical={false} stroke="var(--color-border)" />
              <XAxis dataKey="label" tick={{ fontSize: 10 }} interval="preserveStartEnd" minTickGap={8} />
              <YAxis allowDecimals={false} tick={{ fontSize: 10 }} />
              <Tooltip cursor={{ fill: "rgba(0,0,0,0.04)" }} />
              {series.map((s) => (
                <Bar key={s.key} dataKey={s.key} name={s.label} fill={s.color} radius={[2, 2, 0, 0]} isAnimationActive={false}
                     className="cursor-pointer"
                     onClick={(p) => p && onPick({ metric: s.metric, from: p.from || p.payload?.from, to: p.to || p.payload?.to,
                       title: `${s.label} · ${p.label || p.payload?.label}` })} />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}

const COLUMNS = [
  { key: "walkins", label: "Walk-ins", metric: "walkins" },
  { key: "converted", label: "Made leads", metric: "walkins_converted" },
  { key: "rate", label: "Conversion", rate: true },
  { key: "leads", label: "Leads", metric: "leads" },
  { key: "leads_won", label: "Leads won", metric: "leads_won" },
  { key: "quotes", label: "Quotations", metric: "quotes" },
  { key: "quote_value", label: "Quoted ₹", metric: "quotes", money: true },
  { key: "won_value", label: "Won ₹", metric: "quotes_won", money: true },
  { key: "overdue", label: "Overdue follow-ups", metric: "followups_overdue", alert: true },
];
// Partner analytics adds the money columns (present only when the server sends them).
const PARTNER_COLUMNS = [
  { key: "sales_value", label: "Sales ₹", metric: "sales", money: true },
  { key: "collected", label: "Collected ₹", metric: "sales", money: true },
];

/**
 * One row per person handling walk-ins, leads and quotations (the promoters' scorecard). Headings sort; a number
 * opens that person's records; the name filters the whole dashboard to them where the Role may pick a person.
 */
export function PeopleScorecard({ people, canPick, onPick, onFilterPerson }) {
  const [sort, setSort] = useState({ key: "walkins", dir: -1 });
  const columns = (people || []).some((p) => p.sales_value !== undefined) ? [...COLUMNS, ...PARTNER_COLUMNS] : COLUMNS;
  const rows = useMemo(() => {
    const out = [...(people || [])];
    out.sort((a, b) => {
      const x = a[sort.key] ?? -1; const y = b[sort.key] ?? -1;
      return (x > y ? 1 : x < y ? -1 : a.name.localeCompare(b.name)) * sort.dir;
    });
    return out;
  }, [people, sort]);
  const setKey = (key) => setSort((s) => ({ key, dir: s.key === key ? -s.dir : -1 }));
  return (
    <Card title="Scorecard by person" hint="Walk-ins attended, leads, quotations and follow-ups per person. Click a number to see the records; click a heading to sort."
          testid="score-people" className="lg:col-span-3">
      {!rows.length ? <p className="text-sm text-[var(--color-text-muted)] py-6 text-center">No records for these filters.</p> : (
        <div className="overflow-x-auto -mx-4 px-4">
          <table className="w-full text-sm min-w-[860px]">
            <thead>
              <tr className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)] border-b border-[var(--color-border)]">
                <th className="text-left font-medium py-2 pr-2">Person</th>
                {columns.map((c) => (
                  <th key={c.key} className="text-right font-medium py-2 px-2 whitespace-nowrap" aria-sort={sort.key === c.key ? (sort.dir > 0 ? "ascending" : "descending") : "none"}>
                    <button type="button" onClick={() => setKey(c.key)} className="hover:underline">
                      {c.label}{sort.key === c.key ? (sort.dir > 0 ? " ▲" : " ▼") : ""}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.name} className="border-b border-[var(--color-border)] last:border-0 hover:bg-[var(--color-surface-muted)]" data-testid="score-person">
                  <td className="py-1.5 pr-2 font-medium max-w-[180px]">
                    {canPick && p.name !== "Unassigned" ? (
                      <button type="button" onClick={() => onFilterPerson(p.name)} className="inline-flex items-center gap-1 hover:underline text-left truncate max-w-full"
                              title={`Show the dashboard for ${p.name}`}>
                        <span className="truncate">{p.name}</span><Filter size={11} className="shrink-0 text-[var(--color-text-muted)]" aria-hidden />
                      </button>
                    ) : <span className="truncate block">{p.name}</span>}
                    {p.shared > 0 && (
                      <span className="block text-[10px] font-normal text-[var(--color-text-muted)]" data-testid="score-person-shared"
                            title="Records shared with others: each person counts them, money is split by their share">
                        {p.shared} shared
                      </span>
                    )}
                  </td>
                  {columns.map((c) => {
                    const v = p[c.key];
                    if (c.rate) return <td key={c.key} className="text-right tabular-nums px-2 text-[var(--color-text-muted)]">{v === null || v === undefined ? "—" : `${v}%`}</td>;
                    const shown = c.money ? (v ? inr(v) : "—") : v;
                    return (
                      <td key={c.key} className="text-right tabular-nums px-2">
                        {v ? (
                          <button type="button" onClick={() => onPick({ metric: c.metric, person: p.name, title: `${p.name} · ${c.label}` })}
                                  className={`hover:underline ${c.alert ? "text-red-700 font-semibold" : "text-[var(--color-primary)]"}`}>{shown}</button>
                        ) : <span className="text-[var(--color-text-muted)]">{c.money ? "—" : 0}</span>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

const DIVISION_COLUMNS = [
  { key: "walkins", label: "Walk-ins", metric: "walkins" },
  { key: "converted", label: "Made leads", metric: "walkins_converted" },
  { key: "leads", label: "Leads", metric: "leads" },
  { key: "quotes", label: "Quotations", metric: "quotes" },
  { key: "quote_value", label: "Quoted ₹", metric: "quotes", money: true },
  { key: "won_value", label: "Won ₹", metric: "quotes_won", money: true },
  { key: "sales", label: "Orders", metric: "sales" },
  { key: "sales_value", label: "Sales ₹", metric: "sales", money: true },
  { key: "collected", label: "Collected ₹", metric: "sales", money: true },
  { key: "balance", label: "Balance due ₹", metric: "sales_balance", money: true, alert: true },
];

/**
 * Partner analytics (docs/SALES_DASHBOARDS.md "Partner analytics"): the whole company by division, from walk-ins to
 * money collected, with a total row. A number opens its records for that division; the name filters the dashboard.
 */
export function DivisionBreakdown({ rows, onPick, onFilterDivision }) {
  if (!rows?.length) return null;
  const total = Object.fromEntries(DIVISION_COLUMNS.map((c) => [c.key, rows.reduce((a, r) => a + (r[c.key] || 0), 0)]));
  const cell = (c, v, division) => {
    const shown = c.money ? (v ? inr(v) : "—") : v;
    if (!v) return <span className="text-[var(--color-text-muted)]">{c.money ? "—" : 0}</span>;
    return (
      <button type="button" onClick={() => onPick({ metric: c.metric, division, title: `${division || "All divisions"} · ${c.label}` })}
              className={`hover:underline ${c.alert ? "text-red-700 font-semibold" : "text-[var(--color-primary)]"}`}>{shown}</button>
    );
  };
  return (
    <Card title="By division" hint="Partner analytics: every division from walk-ins to money collected. Balance due is what open orders still owe today."
          testid="score-divisions" className="lg:col-span-3">
      <div className="overflow-x-auto -mx-4 px-4">
        <table className="w-full text-sm min-w-[900px]">
          <thead>
            <tr className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)] border-b border-[var(--color-border)]">
              <th className="text-left font-medium py-2 pr-2">Division</th>
              {DIVISION_COLUMNS.map((c) => <th key={c.key} className="text-right font-medium py-2 px-2 whitespace-nowrap">{c.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.division} className="border-b border-[var(--color-border)] hover:bg-[var(--color-surface-muted)]" data-testid="score-division">
                <td className="py-1.5 pr-2 font-medium">
                  <button type="button" onClick={() => onFilterDivision(r.division)} className="inline-flex items-center gap-1 hover:underline" title={`Show the dashboard for ${r.division}`}>
                    {r.division}<Filter size={11} className="text-[var(--color-text-muted)]" aria-hidden />
                  </button>
                </td>
                {DIVISION_COLUMNS.map((c) => <td key={c.key} className="text-right tabular-nums px-2">{cell(c, r[c.key], r.division)}</td>)}
              </tr>
            ))}
            {rows.length > 1 && (
              <tr className="font-semibold">
                <td className="py-1.5 pr-2">Total</td>
                {DIVISION_COLUMNS.map((c) => <td key={c.key} className="text-right tabular-nums px-2">{c.money ? (total[c.key] ? inr(total[c.key]) : "—") : total[c.key]}</td>)}
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
