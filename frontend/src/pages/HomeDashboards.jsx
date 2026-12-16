import usePersistedState from "@/hooks/usePersistedState";
import DashboardTabs from "@/components/home/DashboardTabs";
import SalesDashboards from "@/pages/SalesDashboards";
import SalesDashboard from "@/pages/SalesDashboard";
import TodayPanel from "@/components/home/TodayPanel";
import BusinessPulse from "@/pages/BusinessPulse";
import { useAuth } from "@/context/AuthContext";

/**
 * Home for everyone who works with leads, walk-ins or quotations (docs/SALES_DASHBOARDS.md "Home"): as Lightning
 * Home opens on a dashboard, it opens on the donut Dashboards, with Sales figures one click away. The pick is
 * remembered per browser, so whoever prefers the figures lands there next time. The Today panel sits on top of
 * either view: what needs this person now (docs/TODAY_PANEL.md).
 */
export default function HomeDashboards() {
  const [view, setView] = usePersistedState("home.dashboard", "charts");
  // Outside the signed-in app (tests, a bare render) there is no auth context, so nothing extra is offered.
  const canAccess = useAuth()?.canAccess || (() => false);
  const tabs = (
    <>
      <DashboardTabs homeView={view} onPick={setView} />
      <TodayPanel />
    </>
  );
  if (view === "pulse" && canAccess("analytics")) return <BusinessPulse tabs={tabs} />;
  return view === "figures" ? <SalesDashboard tabs={tabs} /> : <SalesDashboards tabs={tabs} />;
}
