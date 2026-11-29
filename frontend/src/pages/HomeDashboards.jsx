import usePersistedState from "@/hooks/usePersistedState";
import DashboardTabs from "@/components/home/DashboardTabs";
import SalesDashboards from "@/pages/SalesDashboards";
import SalesDashboard from "@/pages/SalesDashboard";

/**
 * Home for everyone who works with leads, walk-ins or quotations (docs/SALES_DASHBOARDS.md "Home"): as Lightning
 * Home opens on a dashboard, it opens on the donut Dashboards, with Sales figures one click away. The pick is
 * remembered per browser, so whoever prefers the figures lands there next time.
 */
export default function HomeDashboards() {
  const [view, setView] = usePersistedState("home.dashboard", "charts");
  const tabs = <DashboardTabs homeView={view} onPick={setView} />;
  return view === "figures" ? <SalesDashboard tabs={tabs} /> : <SalesDashboards tabs={tabs} />;
}
