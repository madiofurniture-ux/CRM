import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import DashboardTabs from "@/components/home/DashboardTabs";
import { Phone, RefreshCw, TrendingDown, TrendingUp } from "lucide-react";
import api from "@/lib/api";
import { inr } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import PageHeader from "@/components/PageHeader";
import MetricCard from "@/components/MetricCard";
import SectionCard from "@/components/SectionCard";
import SecondaryButton from "@/components/SecondaryButton";
import ErrorState from "@/components/ErrorState";
import { telHref } from "@/lib/phone";

const PERIODS = [["today", "Today"], ["week", "This week"], ["month", "This month"], ["quarter", "This quarter"], ["year", "This year"]];
const PREV = { today: "yesterday", week: "last week", month: "last month", quarter: "last quarter", year: "last year" };

function Change({ value, period }) {
  if (value == null) return null;
  const up = value >= 0;
  const Icon = up ? TrendingUp : TrendingDown;
  return (
    <span className={`inline-flex items-center gap-0.5 ${up ? "text-emerald-600" : "text-red-600"}`}>
      <Icon size={12} /> {up ? "+" : ""}{value}% vs {PREV[period]}
    </span>
  );
}

function Bars({ rows, value, label, money = false }) {
  const max = Math.max(1, ...rows.map(value));
  return (
    <ul className="space-y-2">
      {rows.map((r) => (
        <li key={label(r)} className="text-sm">
          <div className="flex justify-between gap-2 mb-0.5"><span className="truncate">{label(r)}</span>
            <span className="font-mono tabular-nums">{money ? inr(value(r)) : value(r)}</span></div>
          <div className="h-2 rounded-full bg-[var(--color-surface-muted)] overflow-hidden">
            <div className="h-full bg-[var(--color-primary)]" style={{ width: `${(value(r) / max) * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

const dayWord = (d) => (d === 0 ? "today" : d < 0 ? `${-d} day${d === -1 ? "" : "s"} late` : d === 1 ? "tomorrow" : `in ${d} days`);

/**
 * The sales dashboard (docs/SALES_DASHBOARD.md): the person's own walk-ins, leads, quotations, follow-ups and sales
 * for a period, against the one before, with the funnel and six months of trend. Managers and administrators can
 * switch to the team, everyone, or one person.
 */
export default function SalesDashboard({ tabs } = {}) {
  const { user } = useAuth();
  const [period, setPeriod] = useState("month");
  const [who, setWho] = useState("me");
  const [d, setD] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const load = useCallback(() => {
    setLoading(true);
    setError(false);
    return api.get(`/dashboard/sales?period=${period}&who=${encodeURIComponent(who)}`, { skipCache: true })
      .then(({ data }) => setD(data)).catch(() => setError(true)).finally(() => setLoading(false));
  }, [period, who]);
  useEffect(() => { load(); }, [load]);

  const tiles = d ? [
    { label: "Walk-ins", value: String(d.visits.count), sub: <><span>{d.visits.to_lead} became leads</span> <Change value={d.visits.change} period={period} /></>, to: "/visitors" },
    { label: "New leads", value: String(d.leads.new), sub: <><span>{d.leads.open} open</span> <Change value={d.leads.change} period={period} /></>, to: "/leads" },
    { label: "Quotations", value: inr(d.quotes.value), sub: <><span>{d.quotes.count} raised · {d.quotes.won} won</span> <Change value={d.quotes.change} period={period} /></>, to: "/quotes" },
    { label: "Follow-ups due", value: String(d.followups.overdue + d.followups.today), sub: `${d.followups.overdue} late · ${d.followups.this_week} later this week`, to: "/follow-ups" },
    { label: "Sales booked", value: inr(d.sales.value), sub: <><span>{d.sales.count} order{d.sales.count === 1 ? "" : "s"}</span> <Change value={d.sales.change} period={period} /></>, to: "/sales" },
    { label: "Collected", value: inr(d.sales.collected), sub: `${inr(d.sales.balance)} still to collect`, to: "/outstanding" },
  ] : [];
  const whoLabel = who === "me" ? "Your" : who === "team" ? "Your team's" : who === "all" ? "Everyone's" : `${who}'s`;

  return (
    <div className="min-h-screen bg-[var(--color-bg)]" data-testid="sales-dashboard">
      <div className="p-4 md:p-6 max-w-[1440px] mx-auto space-y-6">
        <PageHeader eyebrow="SALES" title={`${whoLabel} sales${who === "me" && user?.name ? ` · ${user.name}` : ""}`}
          subtitle="Walk-ins, leads, quotations, follow-ups and sales, compared with the period before."
          actions={(
            <div className="flex flex-wrap items-center gap-2">
              <select value={period} onChange={(e) => setPeriod(e.target.value)} aria-label="Period" data-testid="sdash-period"
                      className="px-2 py-1.5 rounded-lg border border-[var(--color-border)] bg-white text-sm">
                {PERIODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
              <select value={who} onChange={(e) => setWho(e.target.value)} aria-label="Whose figures" data-testid="sdash-who"
                      className="px-2 py-1.5 rounded-lg border border-[var(--color-border)] bg-white text-sm">
                <option value="me">Mine</option>
                <option value="team">My team</option>
                {d?.can_pick && <option value="all">Everyone</option>}
                {d?.can_pick && (d.people || []).map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
              <SecondaryButton onClick={load} disabled={loading} aria-label="Refresh"><RefreshCw size={14} className={loading ? "animate-spin" : ""} /></SecondaryButton>
            </div>
          )} />
        {tabs || <DashboardTabs />}
        {error ? <ErrorState title="Couldn't load the sales dashboard" onRetry={load} /> : (
          <>
            <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 md:gap-4" data-testid="sdash-tiles">
              {!d ? Array.from({ length: 6 }).map((_, i) => <MetricCard key={i} label="" loading />)
                : tiles.map((t) => <MetricCard key={t.label} {...t} />)}
            </div>
            {d && (
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <div className="lg:col-span-7 space-y-6">
                  <SectionCard title="Follow-ups" subtitle="Late first, then today and the rest of the week"
                    action={<Link to="/follow-ups" className="text-xs text-[var(--color-primary)] hover:underline">All follow-ups →</Link>}>
                    {!d.followups.items.length ? <p className="text-sm text-[var(--color-text-muted)]">Nothing due this week.</p> : (
                      <ul className="divide-y divide-[var(--color-border)]" data-testid="sdash-followups">
                        {d.followups.items.map((f) => (
                          <li key={`${f.kind}-${f.id}`} className="py-2.5 flex items-center gap-3">
                            <Link to={f.kind === "quote" ? `/quotes/ws/${f.id}` : `/leads/${f.id}`} className="min-w-0 flex-1 group">
                              <div className="text-sm font-medium truncate group-hover:underline">{f.name || "—"}</div>
                              <div className="text-xs text-[var(--color-text-muted)] truncate">
                                {f.kind === "quote" ? "Quotation" : "Lead"}{f.what ? ` · ${f.what}` : ""}{f.division ? ` · ${f.division}` : ""}</div>
                            </Link>
                            <span className={`text-xs font-semibold shrink-0 ${f.days < 0 ? "text-red-600" : f.days === 0 ? "text-amber-600" : "text-[var(--color-text-muted)]"}`}>{dayWord(f.days)}</span>
                            {f.phone && <a href={telHref(f.phone, f.phone_country_code)} aria-label={`Call ${f.name}`} className="w-8 h-8 grid place-items-center rounded-lg border border-[var(--color-border)] shrink-0"><Phone size={14} /></a>}
                          </li>
                        ))}
                      </ul>
                    )}
                  </SectionCard>
                  <SectionCard title="Last six months" subtitle="Sales booked and quotations raised">
                    <div className="flex items-end gap-2 h-40" data-testid="sdash-trend">
                      {d.trend.map((m) => {
                        const max = Math.max(1, ...d.trend.map((x) => x.sales));
                        return (
                          <div key={m.month} className="flex-1 flex flex-col items-center gap-1 min-w-0">
                            <span className="text-[10px] font-mono text-[var(--color-text-muted)] truncate max-w-full">{m.sales ? inr(m.sales) : ""}</span>
                            <div className="w-full rounded-t bg-[var(--color-primary)]" style={{ height: `${Math.max(2, (m.sales / max) * 100)}px` }} title={`${m.month}: ${inr(m.sales)}`} />
                            <span className="text-[11px]">{m.month}</span>
                            <span className="text-[10px] text-[var(--color-text-muted)]">{m.quotes} quotes</span>
                          </div>
                        );
                      })}
                    </div>
                  </SectionCard>
                </div>
                <div className="lg:col-span-5 space-y-6">
                  <SectionCard title="From walk-in to order" subtitle={`${PERIODS.find(([k]) => k === period)?.[1]}`}>
                    <Bars rows={d.funnel} value={(r) => r.count} label={(r) => r.step} />
                    <p className="text-xs text-[var(--color-text-muted)] mt-3">
                      {d.conversion.lead_to_quote != null ? `${d.conversion.lead_to_quote}% of leads got a quotation. ` : ""}
                      {d.conversion.quote_to_order != null ? `${d.conversion.quote_to_order}% of quotations became orders.` : ""}
                    </p>
                  </SectionCard>
                  <SectionCard title="Open quotations" subtitle={`${d.quotes.open} worth ${inr(d.quotes.open_value)}`}>
                    {d.quotes.by_stage.length ? <Bars rows={d.quotes.by_stage} value={(r) => r.value} label={(r) => `${r.stage} (${r.count})`} money />
                      : <p className="text-sm text-[var(--color-text-muted)]">No open quotations.</p>}
                  </SectionCard>
                  <SectionCard title="Open leads by stage">
                    {d.leads.by_stage.length ? <Bars rows={d.leads.by_stage} value={(r) => r.count} label={(r) => r.stage} />
                      : <p className="text-sm text-[var(--color-text-muted)]">No open leads.</p>}
                  </SectionCard>
                  {d.sales.by_division.length > 0 && (
                    <SectionCard title="Sales by division">
                      <Bars rows={d.sales.by_division} value={(r) => r.value} label={(r) => r.division} money />
                    </SectionCard>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
