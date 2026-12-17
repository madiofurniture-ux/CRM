import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, Phone, RefreshCw } from "lucide-react";
import api from "@/lib/api";
import { inr } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { usePrivacyMode } from "@/context/PrivacyModeContext";
import PageHeader from "@/components/PageHeader";
import MetricCard from "@/components/MetricCard";
import SectionCard from "@/components/SectionCard";
import SecondaryButton from "@/components/SecondaryButton";
import ErrorState from "@/components/ErrorState";
import EmptyState from "@/components/EmptyState";
import PaymentReminders from "@/components/finance/PaymentReminders";
import { telHref } from "@/lib/phone";
import LogVisitorShortcut from "@/components/home/LogVisitorShortcut";

const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
const dayWord = (days) => {
  if (days === 0) return "today";
  if (days < 0) return `${-days} day${days === -1 ? "" : "s"} overdue`;
  return days === 1 ? "tomorrow" : `in ${days} days`;
};
const linkFor = (r) => (r.kind === "project" ? `/projects/${r.id}` : r.customer_id ? `/customers/${r.customer_id}` : "/outstanding");

function DueList({ rows, empty, tone }) {
  if (!rows?.length) return <EmptyState title={empty} />;
  return (
    <ul className="divide-y divide-[var(--color-border)]">
      {rows.map((r) => (
        <li key={`${r.kind}-${r.id}`} className="py-2.5 flex items-center gap-3">
          <Link to={linkFor(r)} className="min-w-0 flex-1 group">
            <div className="text-sm font-medium text-[var(--color-text)] truncate group-hover:underline">{r.customer || "—"}</div>
            <div className="text-xs text-[var(--color-text-muted)]">
              {r.kind === "project" ? "Project" : "Invoice"} {r.ref} · due {dayWord(r.days)}
            </div>
          </Link>
          {r.phone && (
            <a href={telHref(r.phone, r.phone_country_code)} aria-label={`Call ${r.customer}`}
               className="w-9 h-9 grid place-items-center rounded-lg border border-[var(--color-border)] text-[var(--color-text-muted)] hover:text-[var(--color-primary)] shrink-0">
              <Phone size={15} />
            </a>
          )}
          <span className={`text-sm font-semibold font-mono tabular-nums shrink-0 ${tone}`}>{inr(r.amount)}</span>
        </li>
      ))}
    </ul>
  );
}

function Row({ to, label, value, tone = "" }) {
  return (
    <Link to={to} className="flex items-center justify-between gap-3 px-3 py-2.5 rounded-[var(--radius-sm)] border border-[var(--color-border)] hover:bg-[var(--color-surface-muted)] transition-colors">
      <span className="text-sm text-[var(--color-text)]">{label}</span>
      <span className="flex items-center gap-1">
        <span className={`text-sm font-semibold font-mono ${tone}`}>{value}</span>
        <ChevronRight size={14} className="text-[var(--color-text-muted)]" />
      </span>
    </Link>
  );
}

/**
 * The accounts team's home screen (GET /accounts/desk): money owed, what is due to come in, what came in today,
 * money requests waiting and the wallets. A section the person may not see on its own screen is not shown.
 */
export default function AccountsHome() {
  const { user } = useAuth();
  const privacy = usePrivacyMode();
  const hidden = privacy ? privacy.isOtherHidden : true;
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [updatedAt, setUpdatedAt] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    setError(false);
    return api.get("/accounts/desk", { skipCache: true, params: { mask_other: hidden } })
      .then((r) => { setData(r.data); setUpdatedAt(new Date()); })
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, [hidden]);
  useEffect(() => { load(); }, [load]);

  const rec = data?.receivables;
  const due = data?.due;
  const mr = data?.money_requests;
  const wallets = data?.wallets;
  const waiting = num(mr?.counts?.["Pending review"]) + num(mr?.counts?.["Pending transfer"]);
  const busy = loading && !data;

  const tiles = [
    rec && { label: "Owed to us", value: inr(rec.total), sub: `${num(rec.customers)} customer${num(rec.customers) === 1 ? "" : "s"}`, to: "/outstanding" },
    due && { label: "Due today", value: inr(due.today.amount), sub: `${due.today.items.length} receipt${due.today.items.length === 1 ? "" : "s"} expected`, to: "/outstanding" },
    due && { label: "Overdue", value: inr(due.overdue.amount), sub: `${num(due.overdue.count)} past their due date`, to: "/outstanding" },
    data?.received_today && { label: "Received today", value: inr(data.received_today.amount), sub: `${num(data.received_today.count)} payment${num(data.received_today.count) === 1 ? "" : "s"}`, to: "/payments" },
    mr && { label: "Money requests", value: String(num(mr.assigned_to_me)), sub: `waiting on you · ${waiting} open`, to: "/money-requests" },
    wallets && { label: "In wallets", value: wallets.hidden ? "Hidden" : inr(wallets.total), sub: wallets.low ? `${wallets.low} running low` : "All wallets", to: "/cashbook" },
  ].filter(Boolean);

  return (
    <div className="min-h-screen bg-[var(--color-bg)]" data-testid="accounts-home">
      <div className="p-4 md:p-6 max-w-[1440px] mx-auto space-y-6">
        <PageHeader
          eyebrow="ACCOUNTS"
          title={`Accounts desk${user?.name ? ` · ${user.name}` : ""}`}
          subtitle="Who owes us, what should come in today, money requests waiting and what is in each wallet."
          actions={
            <div className="flex flex-wrap items-center gap-2">
              <LogVisitorShortcut />
              <SecondaryButton onClick={load} disabled={loading} aria-label="Refresh">
                <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
                {updatedAt ? `Updated ${updatedAt.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}` : "Refresh"}
              </SecondaryButton>
            </div>
          }
        />

        {error ? (
          <ErrorState title="Couldn't load the accounts desk" hint="The server didn't respond. Check your connection and try again." onRetry={load} />
        ) : (
          <>
            <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 md:gap-4" data-testid="accounts-tiles">
              {busy ? Array.from({ length: 6 }).map((_, i) => <MetricCard key={i} label="" loading />)
                : tiles.map((t) => <MetricCard key={t.label} {...t} />)}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
              <div className="lg:col-span-7 space-y-6">
                {due && <PaymentReminders />}
                {due && (
                  <SectionCard title="Receipts due today" subtitle="Invoices and project payments with today's due date">
                    <DueList rows={due.today.items} empty="Nothing is due today." tone="text-[var(--color-primary)]" />
                  </SectionCard>
                )}
                {due && (
                  <SectionCard title="Overdue" subtitle="Oldest first: call these customers"
                               action={<Link to="/outstanding" className="text-xs text-[var(--color-primary)] hover:underline">Outstanding →</Link>}>
                    <DueList rows={due.overdue.items.slice(0, 12)} empty="Nothing overdue." tone="text-[var(--color-danger)]" />
                  </SectionCard>
                )}
                {due && due.this_week.items.length > 0 && (
                  <SectionCard title="Due this week">
                    <DueList rows={due.this_week.items.slice(0, 12)} empty="" tone="text-[var(--color-text)]" />
                  </SectionCard>
                )}
                {!due && !busy && (
                  <EmptyState title="Receivables are not part of your Role." />
                )}
              </div>

              <div className="lg:col-span-5 space-y-6">
                {mr && (
                  <SectionCard title="Money requests">
                    <div className="space-y-2" data-testid="accounts-money-requests">
                      <Row to="/approvals" label="Waiting on you" value={num(mr.assigned_to_me)}
                           tone={num(mr.assigned_to_me) ? "text-[var(--color-primary)]" : "text-[var(--color-text-muted)]"} />
                      <Row to="/money-requests" label="To review" value={`${num(mr.counts?.["Pending review"])} · ${inr(mr.amounts?.["Pending review"])}`} />
                      <Row to="/money-requests" label="Approved, to pay out" value={`${num(mr.counts?.["Pending transfer"])} · ${inr(mr.amounts?.["Pending transfer"])}`} />
                    </div>
                  </SectionCard>
                )}
                {wallets && (
                  <SectionCard title="Wallets" subtitle={wallets.hidden ? "Balances hidden: turn off privacy mode to see them" : "Lowest first"}
                               action={<Link to="/cashbook" className="text-xs text-[var(--color-primary)] hover:underline">Cashbooks →</Link>}>
                    {wallets.items.length === 0 ? <EmptyState title="No active wallets." /> : (
                      <ul className="divide-y divide-[var(--color-border)]" data-testid="accounts-wallets">
                        {wallets.items.map((w) => (
                          <li key={w.id} className="py-2.5 flex items-center justify-between gap-3">
                            <span className="text-sm text-[var(--color-text)] truncate">{w.name}</span>
                            <span className={`text-sm font-semibold font-mono tabular-nums ${w.low ? "text-[var(--color-danger)]" : ""}`}>
                              {w.balance == null ? "••••" : inr(w.balance)}
                              {w.low && <span className="ml-2 text-[10px] uppercase tracking-wider">Low</span>}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </SectionCard>
                )}
                {rec && (
                  <SectionCard title="Who owes the most" subtitle="By age of the order or invoice">
                    <div className="flex flex-wrap gap-2 mb-3">
                      {rec.buckets.map((b) => (
                        <span key={b.id} className="text-xs px-2 py-1 rounded bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]">
                          {b.label}: <b className="font-mono text-[var(--color-text)]">{inr(b.amount)}</b>
                        </span>
                      ))}
                    </div>
                    {rec.top.length === 0 ? <EmptyState title="Nobody owes anything." /> : (
                      <ul className="divide-y divide-[var(--color-border)]">
                        {rec.top.map((c) => (
                          <li key={c.customer_id || c.customer} className="py-2.5 flex items-center justify-between gap-3">
                            <Link to={c.customer_id ? `/customers/${c.customer_id}` : "/outstanding"} className="min-w-0 hover:underline">
                              <div className="text-sm text-[var(--color-text)] truncate">{c.customer || "—"}</div>
                              <div className="text-xs text-[var(--color-text-muted)]">{c.records} open · oldest {c.oldest_days} days</div>
                            </Link>
                            <span className="text-sm font-semibold font-mono tabular-nums">{inr(c.amount)}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </SectionCard>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
