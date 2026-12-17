import usePersistedState from "@/hooks/usePersistedState";
import DashboardTabs from "@/components/home/DashboardTabs";
import SalesDashboards from "@/pages/SalesDashboards";
import SalesDashboard from "@/pages/SalesDashboard";
import HomeOverview from "@/components/home/HomeOverview";
import LogVisitorShortcut from "@/components/home/LogVisitorShortcut";
import BusinessPulse from "@/pages/BusinessPulse";
import { useAuth } from "@/context/AuthContext";

/**
 * Home for everyone who works with leads, walk-ins or quotations (docs/SALES_DASHBOARDS.md "Home"): as Lightning
 * Home opens on a dashboard, it opens on the donut Dashboards, with Sales figures one click away. The pick is
 * remembered per browser, so whoever prefers the figures lands there next time. The Home overview sits on top of
 * either view (docs/HOME_OVERVIEW.md): the month from walk-in to payment, money totals, cards worth a look and My day.
 * It took the Today panel's place: its follow-ups, going-cold and payments live on in My day and the cards.
 */
export default function HomeDashboards() {
  const [view, setView] = usePersistedState("home.dashboard", "charts");
  // Outside the signed-in app (tests, a bare render) there is no auth context, so nothing extra is offered.
  const canAccess = useAuth()?.canAccess || (() => false);
  const tabs = (
    <>
      <HomeOverview />
      {/* The everyday walk-in entry sits beside the dashboard strip, one tap from Home on phone and desktop. */}
      <div className="flex flex-wrap items-center justify-between gap-2" data-testid="home-top-row">
        <div className="min-w-0 max-w-full"><DashboardTabs homeView={view} onPick={setView} /></div>
        <LogVisitorShortcut />
      </div>
    </>
  );
  if (view === "pulse" && canAccess("analytics")) return <BusinessPulse tabs={tabs} />;
  return view === "figures" ? <SalesDashboard tabs={tabs} /> : <SalesDashboards tabs={tabs} />;
}
