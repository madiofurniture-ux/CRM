import { NavLink, useLocation } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";

/**
 * The strip that ties the dashboards together, as Lightning Home ties a person's dashboards: Dashboards (the donut
 * charts), Sales figures, and the Company overview for those who may open it. Home ("/") shows the person's last
 * pick (docs/SALES_DASHBOARDS.md "Home"), so on "/" the lit tab follows `homeView` rather than the address.
 * `onPick` (Home only) switches in place instead of leaving "/".
 */
export const HOME_VIEWS = [
  { id: "charts", to: "/dashboards", label: "Dashboards" },
  { id: "figures", to: "/sales-dashboard", label: "Sales figures" },
];

export default function DashboardTabs({ homeView, onPick }) {
  const { canAccess } = useAuth();
  const { pathname } = useLocation();
  const onHome = pathname === "/";
  const tabs = [...HOME_VIEWS];
  // Sales & collections (docs/BUSINESS_PULSE.md) for those who may open Analytics.
  if (canAccess("analytics")) tabs.push({ id: "pulse", to: "/pulse", label: "Sales & collections" });
  if (canAccess("dashboard")) tabs.push({ id: "overview", to: "/overview", label: "Company overview" });
  const lit = (t) => (onHome ? t.id === homeView : pathname === t.to);
  return (
    <div className="inline-flex items-center gap-1 bg-[var(--surface-2)] rounded-lg p-0.5 max-w-full overflow-x-auto" data-testid="dashboard-tabs">
      {tabs.map((t) => {
        const cls = `px-3 py-1.5 text-sm rounded-md font-medium whitespace-nowrap shrink-0 transition ${
          lit(t) ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`;
        if (onHome && onPick && t.id !== "overview") {
          return (
            <button key={t.id} type="button" className={cls} aria-pressed={lit(t)} data-testid={`dashboard-tab-${t.id}`}
                    onClick={() => onPick(t.id)}>{t.label}</button>
          );
        }
        return <NavLink key={t.id} to={t.to} state={{ picked: true }} className={cls} data-testid={`dashboard-tab-${t.id}`}>{t.label}</NavLink>;
      })}
    </div>
  );
}
