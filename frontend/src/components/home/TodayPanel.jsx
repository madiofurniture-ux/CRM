import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CalendarClock, Snowflake, Stamp, IndianRupee, PackageMinus, ChevronRight, RefreshCw, Sparkles } from "lucide-react";
import api from "@/lib/api";
import { inr } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";

const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);

/** Reads one source; a refusal or failure hides that tile instead of showing an error (the person may simply not
 * have that module). */
const quiet = (url, pick) => api.get(url, { skipCache: true }).then((r) => pick(r.data || {})).catch(() => null);

/**
 * "Today" on Home (docs/TODAY_PANEL.md): what needs this person now, each with one tap to the list behind it, as
 * Salesforce's Home "Today's tasks / Assistant" and Dynamics 365's "Up next" do. Built only from screens the CRM
 * already has, so every number matches the page it opens:
 *  - Follow-ups due      GET /followups/summary   (overdue + today)        -> /follow-ups (Overdue, else Today)
 *  - Going cold          GET /followups/going-cold                         -> /follow-ups?bucket=going_cold
 *  - Waiting for you     GET /approvals/count                              -> /items-to-approve
 *  - Payments overdue    GET /finance/receivables (past the due date)      -> /outstanding
 *  - Low stock           GET /inventory/low-stock                          -> /inventory?low=1
 * Each tile is asked for only when the person can open the page it links to.
 */
export default function TodayPanel() {
  const { user, canAccess, canCompanyWide } = useAuth();
  const [tiles, setTiles] = useState(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    const jobs = [];
    if (canAccess("leads")) {
      jobs.push(quiet("/followups/summary", (d) => {
        const c = d.counts || {};
        const total = num(c.overdue) + num(c.today);
        return { id: "followups", icon: CalendarClock, label: "Follow-ups due", value: String(total),
                 sub: `${num(c.overdue)} overdue, ${num(c.today)} today`,
                 // Opens the Overdue list when there is any, else Today's; both counts sit side by side at the top.
                 to: `/follow-ups?bucket=${num(c.overdue) > 0 ? "overdue" : "today"}`,
                 urgent: num(c.overdue) > 0 };
      }));
      jobs.push(quiet("/followups/going-cold", (d) => {
        const c = d.counts || {};
        return { id: "cold", icon: Snowflake, label: "Going cold", value: String(num(c.total)),
                 sub: num(c.value) > 0 ? `${inr(num(c.value))} at stake` : "No deals going quiet",
                 to: "/follow-ups?bucket=going_cold", urgent: num(c.total) > 0 };
      }));
    }
    if (canAccess("approvals")) {
      jobs.push(quiet("/approvals/count", (d) => ({
        id: "approvals", icon: Stamp, label: "Waiting for your approval", value: String(num(d.waiting)),
        sub: num(d.waiting) ? "Quotations, discounts and other requests" : "Nothing waiting", to: "/items-to-approve",
        urgent: num(d.waiting) > 0 })));
    }
    if (canAccess("outstanding") && canCompanyWide(["sales", "invoice-gen", "cashbook"])) {
      jobs.push(quiet("/finance/receivables?basis=due", (d) => {
        const late = (d.invoices || []).filter((i) => num(i.days_overdue) > 0);
        const value = late.reduce((s, i) => s + num(i.balance), 0);
        return { id: "payments", icon: IndianRupee, label: "Payments overdue", value: inr(value),
                 sub: `${late.length} invoice${late.length === 1 ? "" : "s"} past the due date`, to: "/outstanding",
                 urgent: late.length > 0 };
      }));
    }
    if (canAccess("inventory")) {
      jobs.push(quiet("/inventory/low-stock", (d) => ({
        id: "stock", icon: PackageMinus, label: "Low stock", value: String(num(d.count)),
        sub: num(d.out) ? `${num(d.out)} out of stock` : "At or below the reorder level", to: "/inventory?low=1",
        urgent: num(d.out) > 0 })));
    }
    return Promise.all(jobs).then((rows) => {
      setTiles(rows.filter(Boolean));
      setLoading(false);
    });
  }, [canAccess, canCompanyWide]);

  // Read once per sign-in; the Refresh button reads again.
  useEffect(() => { load(); }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!loading && (!tiles || tiles.length === 0)) return null;
  const needs = (tiles || []).filter((t) => t.urgent).length;
  const first = (user?.name || "").split(" ")[0];

  return (
    <section className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] p-4 shadow-[var(--shadow-card)]"
             data-testid="today-panel" aria-label="Today">
      <div className="flex items-center justify-between gap-3 mb-3">
        <div className="flex items-center gap-2 min-w-0">
          <Sparkles size={16} className="text-[var(--color-primary)] shrink-0" />
          <h2 className="font-heading font-semibold text-[var(--color-navy)] truncate">
            Today{first ? ` for ${first}` : ""}
          </h2>
          {!loading && (
            <span className={`tone-pill ${needs ? "tone-pill--closing" : "tone-pill--won"}`} data-testid="today-needs">
              {needs ? `${needs} need${needs === 1 ? "s" : ""} you` : "All clear"}
            </span>
          )}
        </div>
        <button type="button" onClick={load} disabled={loading} aria-label="Refresh today"
                className="p-1.5 rounded-md text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)]">
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
        </button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-2">
        {loading && !tiles
          ? Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-[74px] rounded-[var(--radius-sm)] bg-[var(--color-surface-muted)] animate-pulse" />
          ))
          : tiles.map((t) => {
            const Icon = t.icon;
            return (
              <Link key={t.id} to={t.to} data-testid={`today-${t.id}`}
                    className={`group flex items-center gap-3 p-3 rounded-[var(--radius-sm)] border transition-colors hover:bg-[var(--color-surface-muted)] ${
                      t.urgent ? "border-[var(--color-primary)]" : "border-[var(--color-border)]"}`}>
                <span className={`grid place-items-center w-9 h-9 rounded-full shrink-0 ${
                  t.urgent ? "bg-[var(--color-primary)] text-white" : "bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]"}`}>
                  <Icon size={16} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-xs text-[var(--color-text-muted)] truncate">{t.label}</span>
                  <span className="block text-lg font-bold text-[var(--color-navy)] tabular-nums leading-tight">{t.value}</span>
                  <span className="block text-[11px] text-[var(--color-text-muted)] truncate">{t.sub}</span>
                </span>
                <ChevronRight size={14} className="text-[var(--color-text-muted)] group-hover:translate-x-0.5 transition-transform" />
              </Link>
            );
          })}
      </div>
    </section>
  );
}
