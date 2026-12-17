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
  leads: { followups: "Follow-ups" },
  quotes: { quotes: "Quotes", deals: "Deals board", pipeline: "Quotation board", "quote-followups": "Follow-ups" },
  whatsapp: { whatsapp: "Inbox", "whatsapp-campaigns": "Campaigns" },
};

// Screens whose own record pages (/contacts/:id) should keep their tab lit.
const SUB_PAGES = ["contacts"];

export default function SectionTabs({ group }) {
  const { user, canAccess, canOpen, canSeeCost } = useAuth();
  const tabs = [group, ...(TAB_GROUPS[group] || [])]
    .map((id) => NAV.find((n) => n.id === id))
    .filter((item) => item
      && !(item.adminOnly && user?.role !== "admin")
      && !(item.costOnly && !canSeeCost)
      && (canOpen ? canOpen(item) : canAccess(item.perm || item.id)));
  if (tabs.length < 2) return null;
  return (
    <div className="px-4 sm:px-6 -mt-1 mb-4">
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
