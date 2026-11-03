import { NavLink } from "react-router-dom";
import { NAV } from "@/lib/nav";
import { useAuth } from "@/context/AuthContext";

/**
 * Daily Planner, Tasks, Meet Planner, Lead Follow-ups and Work Scheduler are one workflow — planning the
 * day, for yourself or (Work Scheduler) for the team — wearing five separate sidebar rows. This strip ties
 * them together without touching any of their own logic: each stays its own route, own tests, own
 * permission grant (their sidebar rows are hidden in navModel.js's HIDDEN_FROM_SIDEBAR); this is only how
 * you move between them.
 */
const TAB_IDS = ["daily-planner", "tasks", "meetplan", "followups", "work-schedule"];
const SHORT_LABEL = { "daily-planner": "Today", meetplan: "Meetings", followups: "Follow-ups", "work-schedule": "Team" };

export default function PlannerTabs() {
  const { canAccess } = useAuth();
  const tabs = TAB_IDS.map((id) => NAV.find((n) => n.id === id)).filter((item) => item && canAccess(item.perm || item.id));
  if (tabs.length < 2) return null;
  return (
    <div className="px-4 sm:px-6 -mt-1 mb-4">
      <div className="inline-flex items-center gap-1 bg-[var(--surface-2)] rounded-lg p-0.5 max-w-full overflow-x-auto" data-testid="planner-tabs">
        {tabs.map((item) => (
          <NavLink key={item.id} to={item.to} data-testid={`planner-tab-${item.id}`}
            className={({ isActive }) => `px-3 py-1.5 text-sm rounded-md font-medium whitespace-nowrap shrink-0 transition ${
              isActive ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}>
            {SHORT_LABEL[item.id] || item.label}
          </NavLink>
        ))}
      </div>
    </div>
  );
}
