import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Sparkles, RefreshCw, Phone, MapPin, IndianRupee, ChevronRight } from "lucide-react";
import api from "@/lib/api";
import { inr } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import usePersistedState from "@/hooks/usePersistedState";

/**
 * The top of Home (docs/HOME_OVERVIEW.md), from the MADIO CRM redesign page (owner, Dec 17 2026):
 *  - this month from walk-in to fully paid, with the biggest drop named;
 *  - four money totals (booked, customers owe, we owe vendors, architect commissions), each only for those who may
 *    see it. The server decides: "we owe vendors" is purchase cost, so it comes back only with landing-price access;
 *  - "Worth your attention": rule cards (big quotes gone quiet, vendor orders at risk, quotes the customer keeps
 *    opening), no paid AI;
 *  - My day: calls due, site visits today and payments to collect, with filters and one tap to each.
 * Salesforce's Lightning Home has a Today panel and Einstein cards; Dynamics 365 has the sales accelerator work list
 * and assistant cards. This takes the Dynamics work list and rule cards that cost nothing to run.
 */
export const DIVISION_CHIPS = [
  { id: "", label: "All divisions" },
  { id: "Furniture", label: "Furniture" },
  { id: "MAP", label: "Madio Architectural Plasters" },
  { id: "D&W", label: "Doors and Windows" },
];

const TONE = {
  negative: "bg-[var(--color-danger-soft,#fef1ee)] text-[var(--color-danger,#ba0517)]",
  attention: "bg-[var(--color-warning-soft,#fef1e6)] text-[var(--color-warning,#a96404)]",
  positive: "bg-[var(--color-success-soft,#ebf7e6)] text-[var(--color-success,#2e844a)]",
};

const card = "bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] shadow-[var(--shadow-card)]";

export function greeting(hour) {
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

function istHour() {
  try {
    return Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hour12: false, timeZone: "Asia/Kolkata" })
      .format(new Date()));
  } catch { return new Date().getHours(); }
}

function istDay() {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
  } catch { return new Date().toISOString().slice(0, 10); }
}

const dayLabel = () => {
  try {
    return new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "Asia/Kolkata" })
      .format(new Date());
  } catch { return ""; }
};

/** My day rows from the follow-ups summary and today's visits: calls first, then visits, then payments. */
export function myDayRows(summary, visits) {
  const rows = [];
  const s = summary || {};
  for (const [bucket, late] of [["overdue", true], ["today", false]]) {
    for (const l of s[bucket] || []) {
      rows.push({ key: `lead-${l.id}`, kind: "call", late,
                  title: `Call ${l.name || "the customer"}`,
                  sub: [l.next_action, l.division, late ? `due ${l.follow_up_date}` : "due today"].filter(Boolean).join(" · "),
                  to: `/leads/${l.id}`, phone: l.phone || "" });
    }
  }
  for (const v of visits || []) {
    if (["Done", "Cancelled"].includes(v.status)) continue;
    const time = String(v.scheduled_at || "").slice(11, 16);
    const what = String(v.type || "visit");
    rows.push({ key: `visit-${v.id}`, kind: "visit", late: false,
                title: `${what.charAt(0).toUpperCase()}${what.slice(1)} visit${v.site_name ? `, ${v.site_name}` : ""}`,
                sub: [v.division, time ? `today ${time}` : "today"].filter(Boolean).join(" · "),
                to: "/service/visits" });
  }
  for (const p of s.overdue_payments || []) {
    rows.push({ key: `pay-${p.project_id}`, kind: "payment", late: true,
                title: `Collect payment from ${p.customer || "the customer"}`,
                sub: [p.project_no, p.next_payment_due ? `was due ${p.next_payment_due}` : ""].filter(Boolean).join(" · "),
                to: `/projects/${p.project_id}`, phone: p.phone || "" });
  }
  return rows;
}

/** The two Today-panel tiles that live on as cards: approvals waiting and items out of or low on stock. */
export function extraCards(waiting, low) {
  const out = [];
  if (waiting > 0) {
    out.push({ id: "approvals", tone: "attention", tag: "Waiting for you",
               title: `${waiting} approval${waiting === 1 ? "" : "s"} waiting: quotations, discounts and other requests`,
               action: "Review approvals", to: "/items-to-approve" });
  }
  const n = Number(low?.count) || 0;
  if (n > 0) {
    const out0 = Number(low?.out) || 0;
    out.push({ id: "stock", tone: out0 ? "negative" : "attention", tag: "Low stock",
               title: out0 ? `${out0} item${out0 === 1 ? "" : "s"} out of stock, ${n} at or below the reorder level`
                 : `${n} item${n === 1 ? "" : "s"} at or below the reorder level`,
               action: "Open stock", to: "/inventory?low=1" });
  }
  return out;
}

const KIND_FILTERS = [
  { id: "all", label: "All" }, { id: "call", label: "Calls" }, { id: "visit", label: "Site visits" },
  { id: "payment", label: "Payments" },
];

function MoneyCard({ label, value, sub, tone = "", testid }) {
  return (
    <div className={`${card} p-4 min-w-0`} data-testid={testid}>
      <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--color-text-muted)] truncate">{label}</div>
      <div className="text-2xl font-bold text-[var(--color-navy)] tabular-nums mt-2 leading-none">{value}</div>
      {sub && <div className={`text-xs mt-2 ${tone || "text-[var(--color-text-muted)]"}`}>{sub}</div>}
    </div>
  );
}

export default function HomeOverview() {
  const auth = useAuth() || {};
  const { user } = auth;
  const canAccess = auth.canAccess || (() => false);
  const [division, setDivision] = usePersistedState("home.division", "");
  const [data, setData] = useState(null);
  const [day, setDay] = useState({ summary: null, visits: [] });
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [extra, setExtra] = useState([]);

  const load = useCallback(() => {
    setLoading(true);
    const q = division ? `?division=${encodeURIComponent(division)}` : "";
    const today = istDay();
    const jobs = [
      api.get(`/home/overview${q}`, { skipCache: true }).then((r) => r.data).catch(() => null),
      canAccess("leads")
        ? api.get(`/followups/summary${q}`, { skipCache: true }).then((r) => r.data).catch(() => null)
        : Promise.resolve(null),
      canAccess(["projects", "leads"]) && user?.id
        ? api.get(`/site-visits?crew=${encodeURIComponent(user.id)}&date_from=${today}&date_to=${today}`, { skipCache: true })
          .then((r) => (Array.isArray(r.data) ? r.data : r.data?.rows || [])).catch(() => [])
        : Promise.resolve([]),
      // Kept from the Today panel this replaced: approvals waiting and stock running out, as cards.
      canAccess("approvals")
        ? api.get("/approvals/count", { skipCache: true }).then((r) => Number(r.data?.waiting) || 0).catch(() => 0)
        : Promise.resolve(0),
      canAccess("inventory")
        ? api.get("/inventory/low-stock", { skipCache: true }).then((r) => r.data || {}).catch(() => ({}))
        : Promise.resolve({}),
    ];
    return Promise.all(jobs).then(([ov, summary, visits, waiting, low]) => {
      setExtra(extraCards(waiting, low));
      setData(ov);
      setDay({ summary, visits });
      setLoading(false);
    });
  }, [division, user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load(); }, [load]);

  const rows = useMemo(() => myDayRows(day.summary, day.visits), [day]);
  const shown = filter === "all" ? rows : rows.filter((r) => r.kind === filter);
  const counts = useMemo(() => rows.reduce((c, r) => ({ ...c, [r.kind]: (c[r.kind] || 0) + 1 }), {}), [rows]);
  const first = (user?.name || "").split(" ")[0];
  const steps = data?.funnel?.steps || [];
  const drop = data?.funnel?.biggest_drop;
  const noLead = steps.find((s) => s.id === "quotes")?.no_lead || 0;
  const money = data?.money || {};
  const cards = [...(data?.attention || []), ...extra];

  return (
    <div className="flex flex-col gap-4" data-testid="home-overview">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[10px] font-mono uppercase tracking-[0.1em] text-[var(--color-text-muted)]">{dayLabel()}</div>
          <h1 className="text-xl sm:text-2xl font-bold text-[var(--color-navy)] mt-1">
            {greeting(istHour())}{first ? `, ${first}` : ""}
          </h1>
        </div>
        <div className="flex items-center gap-2 max-w-full overflow-x-auto" role="group" aria-label="Division">
          {DIVISION_CHIPS.map((d) => (
            <button key={d.id || "all"} type="button" aria-pressed={division === d.id} data-testid={`home-div-${d.id || "all"}`}
                    onClick={() => setDivision(d.id)}
                    className={`min-h-[36px] px-3 rounded-lg border text-xs font-medium whitespace-nowrap shrink-0 ${
                      division === d.id ? "border-[var(--color-primary)] bg-[var(--color-primary-soft,#eef4ff)] text-[var(--color-primary)]"
                        : "border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text)]"}`}>
              {d.label}
            </button>
          ))}
          <button type="button" onClick={load} disabled={loading} aria-label="Refresh Home"
                  className="min-h-[36px] min-w-[36px] grid place-items-center rounded-lg text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)]">
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          </button>
        </div>
      </div>

      {steps.length > 0 && (
        <section className={`${card} p-4 sm:p-5`} aria-label="This month, visitor to payment" data-testid="home-funnel">
          <div className="flex flex-wrap items-baseline justify-between gap-2 mb-3">
            <h2 className="font-semibold text-[var(--color-navy)]">This month, visitor to payment</h2>
            {canAccess("analytics") && <Link to="/pulse" className="text-xs text-[var(--color-primary)]">Open full pipeline</Link>}
          </div>
          <ol className="grid grid-cols-3 md:grid-cols-6 gap-1">
            {steps.map((s, i) => (
              <li key={s.id}>
                <Link to={s.to} data-testid={`funnel-${s.id}`}
                      className={`block px-3 py-2 h-full ${i === 0 ? "rounded-l-full" : ""} ${i === steps.length - 1 ? "rounded-r-full" : ""} rounded-[4px] ${
                        s.value > 0 ? "bg-[var(--color-navy)] text-white" : "bg-[var(--color-surface-muted)] text-[var(--color-navy)]"}`}>
                  <span className="block text-xs font-semibold truncate">{s.name}</span>
                  <span className="block text-lg font-bold tabular-nums">{s.value}</span>
                  {s.from_earlier > 0 && (
                    <span className="block text-[10px] opacity-80 truncate" data-testid="funnel-leads-earlier">
                      {s.from_earlier} from before this month
                    </span>
                  )}
                </Link>
              </li>
            ))}
          </ol>
          {noLead > 0 && (
            <p className="mt-2 text-xs text-[var(--color-danger,#ba0517)]" data-testid="funnel-no-lead">
              {noLead} quotation{noLead === 1 ? "" : "s"} this month {noLead === 1 ? "has" : "have"} no lead behind {noLead === 1 ? "it" : "them"}.
            </p>
          )}
          <p className="mt-1 text-xs text-[var(--color-text-muted)]">
            Counts every record you can open, whoever made it. A quotation this month also counts its lead, and that lead its walk-in, even if they came earlier.
          </p>
          {drop && (
            <p className="mt-2 text-xs text-[var(--color-text-muted)]" data-testid="funnel-drop">
              Biggest drop: {drop.from.toLowerCase()} to {drop.to.toLowerCase()} ({drop.from_value} to {drop.to_value}).
            </p>
          )}
        </section>
      )}

      {Object.keys(money).length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {money.booked && (
            <MoneyCard testid="money-booked" label="Booked this month" value={inr(money.booked.value)}
                       sub={money.booked.change_pct == null ? `${money.booked.orders} order${money.booked.orders === 1 ? "" : "s"}`
                         : `${money.booked.change_pct >= 0 ? "Up" : "Down"} ${Math.abs(money.booked.change_pct)}% on the same days last month`}
                       tone={money.booked.change_pct == null ? "" : money.booked.change_pct >= 0 ? "text-[var(--color-success,#2e844a)]" : "text-[var(--color-danger,#ba0517)]"} />
          )}
          {money.customers_owe && (
            <MoneyCard testid="money-owe" label="Customers owe" value={inr(money.customers_owe.value)}
                       sub={money.customers_owe.late > 0 ? `${inr(money.customers_owe.late)} on orders over ${money.customers_owe.late_days} days old` : "Nothing older than 30 days"}
                       tone={money.customers_owe.late > 0 ? "text-[var(--color-danger,#ba0517)]" : ""} />
          )}
          {money.vendors_owed && (
            <MoneyCard testid="money-vendors" label="We owe vendors" value={inr(money.vendors_owed.value)}
                       sub={money.vendors_owed.on_order > 0 ? `${inr(money.vendors_owed.on_order)} more on order, not billed yet` : "Billed purchases, less payments"}
                       tone="text-[var(--color-warning,#a96404)]" />
          )}
          {money.commissions && (
            <MoneyCard testid="money-commissions" label="Architect commissions" value={inr(money.commissions.payable_now)}
                       sub={money.commissions.pending > money.commissions.payable_now
                         ? `${inr(money.commissions.pending - money.commissions.payable_now)} more as customers pay` : "Due as customers pay"} />
          )}
        </div>
      )}

      {cards.length > 0 && (
        <section className={`${card} p-4 sm:p-5`} aria-label="Worth your attention" data-testid="home-attention">
          <div className="flex flex-wrap items-baseline justify-between gap-2 mb-3">
            <h2 className="font-semibold text-[var(--color-navy)] flex items-center gap-2">
              <Sparkles size={16} className="text-[var(--color-primary)]" />Worth your attention
            </h2>
            <span className="text-xs text-[var(--color-text-muted)]">Spotted from calls, quotes, vendor orders, e-way bills and shared links</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {cards.map((c) => (
              <div key={c.id} className="border border-[var(--color-border)] rounded-[var(--radius-md,0.5rem)] p-3 flex flex-col gap-2"
                   data-testid={`attention-${c.id}`}>
                <span className={`self-start text-[11px] font-semibold px-2 py-0.5 rounded-full ${TONE[c.tone] || ""}`}>{c.tag}</span>
                <div className="text-sm font-semibold text-[var(--color-navy)]">{c.title}</div>
                <Link to={c.to} className="text-xs font-semibold text-[var(--color-primary)] min-h-[32px] inline-flex items-center">{c.action}</Link>
              </div>
            ))}
          </div>
        </section>
      )}

      {(rows.length > 0 || day.summary) && (
        <section className={`${card} p-4 sm:p-5`} aria-label="My day" data-testid="home-my-day">
          <h2 className="font-semibold text-[var(--color-navy)]">My day</h2>
          <div className="text-xs text-[var(--color-text-muted)] mb-2">Calls due, site visits today and payments to collect, late ones first</div>
          <div className="flex gap-1.5 flex-wrap mb-2" role="group" aria-label="Filter my day">
            {KIND_FILTERS.map((f) => {
              const n = f.id === "all" ? rows.length : counts[f.id] || 0;
              if (f.id !== "all" && !n) return null;
              return (
                <button key={f.id} type="button" aria-pressed={filter === f.id} data-testid={`myday-${f.id}`}
                        onClick={() => setFilter(f.id)}
                        className={`min-h-[32px] px-3 rounded-lg border text-xs font-medium ${
                          filter === f.id ? "border-[var(--color-primary)] text-[var(--color-primary)] bg-[var(--color-primary-soft,#eef4ff)]"
                            : "border-[var(--color-border)] text-[var(--color-text)]"}`}>
                  {f.label} {n}
                </button>
              );
            })}
          </div>
          {shown.length === 0 ? (
            <p className="text-sm text-[var(--color-text-muted)] py-3">Nothing due today.</p>
          ) : (
            <ul className="flex flex-col">
              {shown.slice(0, 12).map((r) => {
                const Icon = r.kind === "visit" ? MapPin : r.kind === "payment" ? IndianRupee : Phone;
                return (
                  <li key={r.key} className="flex items-center gap-3 py-2.5 border-t border-[var(--color-border)] first:border-t-0">
                    <span className={`w-2 h-2 rounded-full shrink-0 ${r.late ? "bg-[var(--color-danger,#ba0517)]" : "bg-[var(--color-primary)]"}`} />
                    <Link to={r.to} className="flex-1 min-w-0">
                      <span className="block text-sm font-semibold text-[var(--color-navy)] truncate">{r.title}</span>
                      <span className="block text-xs text-[var(--color-text-muted)] truncate">{r.sub}</span>
                    </Link>
                    {r.phone ? (
                      <a href={`tel:${r.phone}`} aria-label={`Call ${r.title}`}
                         className="min-h-[36px] min-w-[36px] grid place-items-center rounded-md border border-[var(--color-border)] text-[var(--color-text)]">
                        <Icon size={14} />
                      </a>
                    ) : (
                      <Link to={r.to} aria-label="Open" className="min-h-[36px] min-w-[36px] grid place-items-center rounded-md border border-[var(--color-border)]">
                        <ChevronRight size={14} />
                      </Link>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {shown.length > 12 && <Link to="/follow-ups" className="text-xs text-[var(--color-primary)]">See all {shown.length}</Link>}
        </section>
      )}
    </div>
  );
}
