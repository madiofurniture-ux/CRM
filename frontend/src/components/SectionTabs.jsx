import { NavLink } from "react-router-dom";
import { NAV } from "@/lib/nav";
import { TAB_GROUPS } from "@/lib/apps";
import { useAuth } from "@/context/AuthContext";

/**
 * The strip under a page's header that ties one job's screens together: Leads · Follow-ups · Call Log, or
 * Quotes · Deals board · Quotation board · Follow-ups · Quote Builder. The app's tab row carries only the first of each
 * (lib/apps.js TAB_GROUPS); the rest are reached from here. Every screen keeps its own route, tests and
 * permission grant: this is only how you move between them, the same idea as Daily Planner's PlannerTabs.
 * A screen the person can't open is left out, and with fewer than two the strip isn't drawn.
 */
const LABELS = {
  dashboard: { dashboard: "Home", "start-here": "Start here" },
  leads: { followups: "Follow-ups", whatsapp: "WhatsApp", "whatsapp-campaigns": "Campaigns", "email-campaigns": "Email" },
  quotes: { quotes: "Quotes", deals: "Deals board", forecast: "Forecast", pipeline: "Quotation board", "quote-followups": "Follow-ups" },
  service: { service: "Service & Warranty", feedback: "Feedback" },
  inventory: { inventory: "Stock", "inv-analytics": "Analytics" },
  "purchase-orders": { "purchase-orders": "Purchase orders", "manufacturer-orders": "Vendor orders", procurement: "Vendor quotes" },
  "stock-transfers": { "stock-transfers": "Transfers", "stock-counts": "Counts", "stock-ledger": "Ledger" },
  "invoice-gen": { "invoice-gen": "Tax invoices", "finance-payments": "Payments", "eway-bills": "E-way bills" },
  cashbook: { cashbook: "Wallets & cashbooks", petty: "Petty cash", expenses: "Money requests", tally: "Tally" },
  pnl: { pnl: "Company P&L", "project-pnl": "Project P&L" },
  "sales-charts": { "sales-charts": "Dashboards", "sales-dashboard": "Sales dashboard" },
  analytics: { alerts: "Alerts", executive: "Executive", "record-chain": "Record chain" },
  "data-centre": { "data-centre": "Data Centre", "go-live": "Go-live", "staff-import": "Staff import", "audit-trail": "Audit trail" },
};

// Screens whose own record pages (/contacts/:id) should keep their tab lit.
const SUB_PAGES = ["contacts"];

/** `placement="shell"`: drawn by the app shell above the page (groups no page mounts itself, lib/apps.js
 * PAGE_MOUNTED_GROUPS), so it keeps clear of the page's own header. */
export default function SectionTabs({ group, placement }) {
  const { user, canAccess, canOpen, canSeeCost } = useAuth();
  const tabs = [group, ...(TAB_GROUPS[group] || [])]
    .map((id) => NAV.find((n) => n.id === id))
    .filter((item) => item
      && !(item.adminOnly && user?.role !== "admin")
      && !(item.costOnly && !canSeeCost)
      && (canOpen ? canOpen(item) : canAccess(item.perm || item.id)));
  if (tabs.length < 2) return null;
  return (
    <div className={placement === "shell" ? "px-4 sm:px-6 pt-3" : "px-4 sm:px-6 -mt-1 mb-4"} data-placement={placement || "page"}>
      <div className="inline-flex items-center gap-1 bg-[var(--surface-2)] rounded-lg p-0.5 max-w-full overflow-x-auto" data-testid={`section-tabs-${group}`}>
        {tabs.map((item) => (
          <NavLink key={item.id} to={item.to} end={!SUB_PAGES.includes(item.id)} data-testid={`section-tab-${item.id}`}
            className={({ isActive }) => `px-3 py-1.5 text-sm rounded-md font-medium whitespace-nowrap shrink-0 transition ${
              isActive ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}>
            {LABELS[group]?.[item.id] || item.label}
          </NavLink>
        ))}
      </div>
    </div>
  );
}
