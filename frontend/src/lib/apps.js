// Lightning-style navigation: the App Launcher's apps, the tabs each app
// shows, and every object's icon colour. Items come from lib/nav.js (the one
// list of pages, routes and permissions); this only groups and colours them.
import { NAV } from "@/lib/nav";

export const APPS = [
  { id: "sales", label: "Sales", blurb: "Leads, deals and orders", color: "#0B827C",
    // Most-used pages first (production usage, Oct 2026), so on a narrow screen it's the occasional ones
    // (catalogues, the builder) that go under "More". Same order as the sidebar (lib/navModel.js).
    // Ten tabs, along the way a sale goes. Each of Leads, Quotes, Customers, Catalogues and Daily Planner also
    // stands for the screens on its strip (TAB_GROUPS below), so nothing sits under "More".
    tabs: ["dashboard", "visitors", "leads", "store-walk", "quotes", "sales", "contacts", "catalogues", "daily-planner",
           "start-here"] },
  { id: "finance", label: "Finance", blurb: "Money, invoices and P&L", color: "#2E6E73",
    tabs: ["outstanding", "invoice-gen", "finance-payments", "expenses", "cashbook", "tally", "pnl", "project-pnl", "incentives", "petty"] },
  { id: "service", label: "Delivery", blurb: "Projects, surveys and service", color: "#3BA755",
    tabs: ["sales", "delivery-challans", "projects", "dwsurvey", "service", "feedback", "outstanding", "daily-planner", "contacts"] },
  { id: "stock", label: "Stock", blurb: "Inventory and purchasing", color: "#8A5A3B",
    tabs: ["inventory", "product-sets", "samples", "map-materials", "stock-ledger", "purchase-orders", "goods-receipts", "stock-counts", "stock-transfers", "procurement", "manufacturer-orders", "inv-analytics"] },
  { id: "people", label: "People", blurb: "Your day, attendance and payroll", color: "#C98A1B",
    tabs: ["daily-planner", "approvals", "attendance", "payroll", "discussions", "promoter-meetings"] },
  { id: "insights", label: "Insights", blurb: "Analytics and reports", color: "#5867E8",
    tabs: ["dashboard", "pulse", "sales-dashboard", "sales-charts", "analytics", "sales-tracker", "alerts", "reports", "executive", "record-chain"] },
  { id: "admin", label: "Setup", blurb: "Users, workflows and data", color: "#706E6B",
    tabs: ["roles", "workflows", "flows", "forms", "data-centre", "audit-trail", "go-live", "staff-import", "data-check", "recycle-bin"] },
];

// Object icon tiles, as Lightning colours each object type.
export const OBJECT_COLOR = {
  dashboard: "#5867E8", pulse: "#0B827C", analytics: "#5867E8", "sales-tracker": "#5867E8", alerts: "#E4A201", reports: "#5867E8",
  executive: "#5867E8", "record-chain": "#5867E8", "sales-dashboard": "#0B827C", "sales-charts": "#5867E8",
  leads: "#F88962", followups: "#E4A201", calls: "#4BC076", pipeline: "#FCB95B", deals: "#FCB95B", quotes: "#FCB95B",
  "quote-builder": "#FCB95B", catalogues: "#9050E9", "virtual-catalogue": "#9050E9", "architect-studio": "#9050E9", "vendor-brochures": "#A86B32", "quote-followups": "#E4A201", "store-walk": "#FCB95B", sales: "#3BA755", "delivery-challans": "#3BA755", visitors: "#F88962",
  customers: "#7F8DE1", architects: "#7F8DE1", contacts: "#7F8DE1", meetplan: "#EB7092", tasks: "#4BC076", "daily-planner": "#4BC076", "work-schedule": "#4BC076",
  projects: "#3BA755", dwsurvey: "#2E6E73", service: "#F2CF5B", feedback: "#E4A201", outstanding: "#BA0517",
  inventory: "#8A5A3B", "stock-ledger": "#8A5A3B", "purchase-orders": "#A86B32", "goods-receipts": "#A86B32", "stock-counts": "#8A5A3B", "stock-transfers": "#8A5A3B", "manufacturer-orders": "#A86B32", procurement: "#A86B32",
  "inv-analytics": "#8A5A3B", "map-materials": "#8A5A3B", "product-sets": "#8A5A3B", samples: "#9050E9",
  "invoice-gen": "#2E6E73", "finance-payments": "#2E6E73", expenses: "#2E6E73", cashbook: "#2E6E73",
  tally: "#2E6E73", pnl: "#2E6E73", "project-pnl": "#2E6E73", incentives: "#2E6E73", petty: "#2E6E73",
  attendance: "#C98A1B", payroll: "#C98A1B", discussions: "#C98A1B", "promoter-meetings": "#C98A1B",
  roles: "#706E6B", workflows: "#706E6B", flows: "#706E6B", forms: "#706E6B", "data-centre": "#706E6B", "audit-trail": "#706E6B",
  "go-live": "#706E6B",
  "data-check": "#706E6B", "recycle-bin": "#706E6B", "start-here": "#0B827C",
  whatsapp: "#25D366", "whatsapp-campaigns": "#25D366",
};

export const NAV_BY_ID = Object.fromEntries(NAV.map((n) => [n.id, n]));

// One job, one tab. Each key is a tab that also stands for the screens listed with it: they are reached from the strip
// under that page's header (components/SectionTabs.jsx; Daily Planner's is components/PlannerTabs.jsx), not from tabs
// of their own. Before this the Sales app had 19 tabs, 8 of them under "More", and People showed Tasks, Meet Planner
// and Work Scheduler in two rows, one above the other.
export const TAB_GROUPS = {
  "daily-planner": ["tasks", "meetplan", "work-schedule"],
  leads: ["followups", "calls"],
  quotes: ["deals", "pipeline", "quote-followups", "quote-builder"],
  // Contacts (docs/CONTACTS.md step 2b) is the one place for people; the Customers and Architects lists (export,
  // column filters, custom fields) stay one click away on its strip.
  contacts: ["customers", "architects"],
  catalogues: ["virtual-catalogue", "architect-studio", "vendor-brochures", "samples"],
  whatsapp: ["whatsapp-campaigns"],
};
export const PLANNER_FOLDED = TAB_GROUPS["daily-planner"];
const LEAD_OF = Object.fromEntries(Object.entries(TAB_GROUPS).flatMap(([lead, pages]) => pages.map((p) => [p, lead])));

/** The ids of an app's tabs for this person. Someone who can't open a group's first page has no strip to reach the
 * others from, so they get those pages as tabs in its place. */
export function tabsFor(app, visible) {
  return app.tabs.flatMap((id) => {
    if (visible(id)) return [id];
    return (TAB_GROUPS[id] || []).filter((f) => !app.tabs.includes(f) && visible(f));
  });
}

/** Which of `items` (an app's tabs) is lit for the page `pageId`: its own tab, else the tab whose strip it is on,
 * else none. */
export function activeTabId(pageId, items) {
  if (items.some((i) => i.id === pageId)) return pageId;
  const lead = LEAD_OF[pageId];
  return lead && items.some((i) => i.id === lead) ? lead : null;
}

// Routes that aren't nav items but belong to one (record pages and editors).
const EXTRA_ROUTES = [
  ["/customers/", "customers"], ["/architects/", "architects"], ["/contacts/", "contacts"], ["/architect-studio/", "architect-studio"], ["/projects/", "projects"], ["/quotes/ws/", "quotes"],
  ["/quotes/builder", "quote-builder"], ["/admin/master-data", "data-centre"], ["/admin/business", "data-centre"],
  ["/admin/custom-fields", "data-centre"], ["/admin/teams", "roles"], ["/admin/roles-permissions", "roles"],
  ["/admin/data-health", "data-centre"], ["/admin/staff-names", "data-centre"], ["/admin/financial-year", "data-centre"],
  ["/approvals", "expenses"], ["/scan/", "store-walk"],
  ["/sales/", "sales"],            // the sales order record page (/sales/:id)
  ["/quotes/", "quotes"],          // the quotation record page (/quotes/:id); /quotes/walk etc. match exactly first
];

/** The nav item a path belongs to: exact route first, then known
 * sub-routes, then the longest route prefix. */
export function navItemForPath(pathname) {
  const exact = NAV.find((n) => n.to === pathname);
  if (exact) return exact;
  const extra = EXTRA_ROUTES.find(([prefix]) => pathname.startsWith(prefix));
  if (extra) return NAV_BY_ID[extra[1]];
  return [...NAV].filter((n) => n.to !== "/" && pathname.startsWith(n.to)).sort((a, b) => b.to.length - a.to.length)[0]
    || NAV_BY_ID.dashboard;
}

/** The app the bar shows for the page `pageId`: the one the person chose while its tabs cover the page, otherwise the
 * first app that covers it (Daily Planner and its strip's pages belong to People first), otherwise the chosen one.
 * `apps` are [{id, items}] already limited to what the person may open. */
export function appForPage(apps, chosenId, pageId) {
  const chosen = apps.find((a) => a.id === chosenId);
  if (chosen && activeTabId(pageId, chosen.items)) return chosen;
  const covering = apps.filter((a) => activeTabId(pageId, a.items));
  const own = covering.filter((a) => activeTabId(pageId, a.items) === pageId);      // a tab of its own beats the strip
  const pool = own.length ? own : covering;
  const home = pool.find((a) => a.id === "people" && activeTabId(pageId, a.items) === "daily-planner");
  return home || pool[0] || chosen || apps[0];
}

/** Which tabs fit in the app bar and which go under "More".
 * widths: { [id]: natural width in px, __more: the More button's width };
 * avail: the row's width. Tabs keep their order; the page you're on always
 * has its tab in the bar (it takes the last place that fits). Until widths
 * are known every tab is shown. */
export function splitTabs(items, widths, avail, currentId) {
  if (!widths || !(avail > 0)) return { shown: items, extra: [] };
  // The active tab is set in bold, a little wider than measured.
  const w = (i) => (widths[i.id] || 0) * (i.id === currentId ? 1.08 : 1);
  if (items.reduce((sum, i) => sum + w(i), 0) <= avail) return { shown: items, extra: [] };
  const room = avail - (widths.__more || 90);
  const shown = [];
  let used = 0;
  for (const i of items) {
    if (used + w(i) > room) break;
    shown.push(i);
    used += w(i);
  }
  const active = items.find((i) => i.id === currentId);
  if (active && !shown.includes(active)) {
    while (shown.length && used + w(active) > room) used -= w(shown.pop());
    shown.push(active);
  }
  return { shown, extra: items.filter((i) => !shown.includes(i)) };
}
