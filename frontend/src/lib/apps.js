// Lightning-style navigation: the App Launcher's apps, the tabs each app
// shows, and every object's icon colour. Items come from lib/nav.js (the one
// list of pages, routes and permissions); this only groups and colours them.
import { NAV } from "@/lib/nav";

// Apps and tabs are in order of use (live server traffic, Dec 11-18 2026: Jags asked for menus "in the order of usage").
// Seven apps, each a short row of tabs for one person's daily job (revamp, Dec 2026). A tab also stands for the
// screens on its strip (TAB_GROUPS below), so about 35 tabs reach all ~75 pages and nothing hides under "More" on a
// laptop. Ids stay as they were (people's saved app choice keeps working); the labels say what each app is for.
export const APPS = [
  { id: "sales", label: "Sales", blurb: "Visitors, leads, quotes and orders", color: "#0B827C",
    // Most-used first (live server traffic, Dec 11-18 2026), so on a narrow screen it's the occasional ones that go under "More".
    tabs: ["dashboard", "quotes", "store-walk", "visitors", "leads", "contacts", "sales", "daily-planner", "catalogues"] },
  { id: "stock", label: "Stock & Buying", blurb: "Stock, receiving, purchase orders and transfers", color: "#8A5A3B",
    tabs: ["inventory", "purchase-orders", "goods-receipts", "stock-transfers"] },
  { id: "service", label: "Delivery", blurb: "Orders, challans, projects and service", color: "#3BA755",
    tabs: ["sales", "delivery-challans", "projects", "dwsurvey", "service"] },
  { id: "finance", label: "Money", blurb: "Receivables, invoices, cash and P&L", color: "#2E6E73",
    tabs: ["accounts-home", "outstanding", "invoice-gen", "cashbook", "pnl"] },
  { id: "people", label: "Team", blurb: "Your day, approvals and attendance", color: "#C98A1B",
    tabs: ["approvals", "daily-planner", "attendance", "discussions", "promoter-meetings"] },
  { id: "insights", label: "Insights", blurb: "Dashboards, collections and reports", color: "#5867E8",
    tabs: ["sales-charts", "pulse", "sales-tracker", "analytics"] },
  { id: "admin", label: "Setup", blurb: "Users, workflows, forms and data", color: "#706E6B",
    tabs: ["roles", "workflows", "forms", "data-centre"] },
];

// Object icon tiles, as Lightning colours each object type.
export const OBJECT_COLOR = {
  dashboard: "#5867E8", pulse: "#0B827C", analytics: "#5867E8", "sales-tracker": "#5867E8", alerts: "#E4A201", reports: "#5867E8",
  executive: "#5867E8", "record-chain": "#5867E8", "sales-dashboard": "#0B827C", "sales-charts": "#5867E8",
  leads: "#F88962", followups: "#E4A201", calls: "#4BC076", pipeline: "#FCB95B", deals: "#FCB95B", forecast: "#FCB95B", quotes: "#FCB95B",
  "quote-builder": "#FCB95B", catalogues: "#9050E9", "virtual-catalogue": "#9050E9", "architect-studio": "#9050E9", "vendor-brochures": "#A86B32", "quote-followups": "#E4A201", "store-walk": "#FCB95B", sales: "#3BA755", "delivery-challans": "#3BA755", visitors: "#F88962",
  customers: "#7F8DE1", architects: "#7F8DE1", contacts: "#7F8DE1", meetplan: "#EB7092", tasks: "#4BC076", "daily-planner": "#4BC076", "work-schedule": "#4BC076",
  projects: "#3BA755", dwsurvey: "#2E6E73", service: "#F2CF5B", feedback: "#E4A201", outstanding: "#BA0517",
  inventory: "#8A5A3B", "stock-ledger": "#8A5A3B", "purchase-orders": "#A86B32", "goods-receipts": "#A86B32", "stock-counts": "#8A5A3B", "stock-transfers": "#8A5A3B", "manufacturer-orders": "#A86B32", procurement: "#A86B32",
  "inv-analytics": "#8A5A3B", "map-materials": "#8A5A3B", "product-sets": "#8A5A3B", samples: "#9050E9",
  "invoice-gen": "#2E6E73", "finance-payments": "#2E6E73", "eway-bills": "#2E6E73", expenses: "#2E6E73", cashbook: "#2E6E73",
  tally: "#2E6E73", "bill-matching": "#2E6E73", "doc-inbox": "#2E6E73", pnl: "#2E6E73", "project-pnl": "#2E6E73", incentives: "#2E6E73", petty: "#2E6E73",
  attendance: "#C98A1B", payroll: "#C98A1B", discussions: "#C98A1B", "promoter-meetings": "#C98A1B",
  roles: "#706E6B", workflows: "#706E6B", flows: "#706E6B", forms: "#706E6B", "data-centre": "#706E6B", "audit-trail": "#706E6B",
  "go-live": "#706E6B",
  "data-check": "#706E6B", "recycle-bin": "#706E6B", "start-here": "#0B827C", "accounts-home": "#2E6E73", greetings: "#706E6B",
  whatsapp: "#25D366", "whatsapp-campaigns": "#25D366", "email-campaigns": "#0B6BCB",
};

export const NAV_BY_ID = Object.fromEntries(NAV.map((n) => [n.id, n]));

// One job, one tab. Each key is a tab that also stands for the screens listed with it: they are reached from the strip
// under that page's header (components/SectionTabs.jsx; Daily Planner's is components/PlannerTabs.jsx), not from tabs
// of their own. Before this the Sales app had 19 tabs, 8 of them under "More", and People showed Tasks, Meet Planner
// and Work Scheduler in two rows, one above the other.
export const TAB_GROUPS = {
  dashboard: ["start-here"],
  "daily-planner": ["tasks", "meetplan", "work-schedule"],
  // WhatsApp joined Leads' strip (revamp, Dec 2026): it is where leads are worked.
  leads: ["followups", "calls", "whatsapp", "whatsapp-campaigns", "email-campaigns"],
  quotes: ["deals", "forecast", "pipeline", "quote-followups", "quote-builder"],
  // Contacts (docs/CONTACTS.md step 2b) is the one place for people; the Customers and Architects lists (export,
  // column filters, custom fields) stay one click away on its strip.
  contacts: ["customers", "architects"],
  catalogues: ["virtual-catalogue", "architect-studio", "vendor-brochures", "samples"],
  service: ["feedback"],
  inventory: ["product-sets", "map-materials", "inv-analytics"],
  // All buying in one place (owner's choice, Dec 17 2026): the Purchase Orders page lists vendor orders and vendor
  // quote requests too ("All buying", components/purchasing/AllBuying.jsx); each keeps its own page on this strip.
  "purchase-orders": ["manufacturer-orders", "procurement"],
  "stock-transfers": ["stock-counts", "stock-ledger"],
  "invoice-gen": ["finance-payments", "eway-bills"],
  // Petty Cash right after Wallets & Cashbooks (owner's choice, Dec 17 2026).
  // Bill Matching beside Tally Sync: it reads the same Tally bills against POs (docs/BILL_MATCHING.md).
  cashbook: ["petty", "expenses", "tally", "bill-matching", "doc-inbox"],
  pnl: ["project-pnl", "incentives"],
  attendance: ["payroll"],
  "sales-charts": ["sales-dashboard"],
  analytics: ["reports", "executive", "record-chain", "alerts"],
  workflows: ["flows"],
  "data-centre": ["go-live", "staff-import", "data-check", "recycle-bin", "audit-trail", "greetings"],
};
// Groups whose pages draw the strip themselves (each page mounts <SectionTabs group=… /> or PlannerTabs under its own
// header). The shell draws the strip for every other group, above the page, so a new group needs no page edits.
export const PAGE_MOUNTED_GROUPS = ["daily-planner", "leads", "quotes", "contacts", "catalogues"];

/** The strip group the page `pageId` belongs to (as its first page or one on it), or null. */
export function groupOf(pageId) {
  if (TAB_GROUPS[pageId]) return pageId;
  return LEAD_OF_PAGE[pageId] || null;
}

/** An app's pages for the launcher: each tab, then the pages on its strip, all the person can open, in order. */
export function pagesFor(app, visible) {
  const out = [];
  app.tabs.forEach((id) => [id, ...(TAB_GROUPS[id] || [])].forEach((p) => {
    if (visible(p) && !out.includes(p)) out.push(p);
  }));
  return out;
}

/** The launcher's sections: each app with its pages, every page under the first app that has it. */
export function launcherSections(apps, visible) {
  const seen = new Set();
  return apps.map((a) => ({ app: a, ids: pagesFor(a, visible).filter((id) => (seen.has(id) ? false : seen.add(id))) }))
    .filter((s) => s.ids.length);
}

// Words people search by that aren't in a page's name, so "e-way", "GRN" or "wallet" find the right page.
export const PAGE_KEYWORDS = {
  "invoice-gen": "gst tax invoice", "eway-bills": "e-way eway bill ewb transport vehicle extend", "delivery-challans": "e-way eway bill dispatch challan dc",
  "goods-receipts": "grn receive receiving inward vendor bill", "purchase-orders": "po buy buying vendor supplier vendor order rfq procurement all buying",
  "manufacturer-orders": "vendor supplier factory", procurement: "rfq vendor supplier quote",
  "stock-transfers": "transfer move godown bollaram kondapur site", inventory: "stock items product godown",
  cashbook: "wallet cash bank", expenses: "money request reimbursement advance", petty: "cash petty",
  outstanding: "receivable dues owed collection", "accounts-home": "accounts finance", pnl: "profit loss margin",
  "finance-payments": "payment receipt split", tally: "tally sync voucher",
  "email-campaigns": "email mail newsletter brevo architect designer builder campaign",
  "bill-matching": "match reconcile three way duplicate bill payment receipt unbilled",
  "doc-inbox": "document inbox whatsapp bill invoice challan payment proof screenshot upload read scan ocr", roles: "users staff access permission",
  workflows: "stages process approval", flows: "automation trigger", "data-centre": "master data import settings",
  approvals: "approve pending", attendance: "leave check in", payroll: "salary pay", dashboard: "home today",
  sales: "orders sales order register", visitors: "walk-in walkin footfall", dwsurvey: "survey measurement site",
  service: "warranty complaint ticket", "store-walk": "showroom scan qr",
};

/** Pages whose name or search words match `term` (whole words or name prefix), best first. */
export function matchPages(items, term, limit = 5) {
  const t = (term || "").trim().toLowerCase();
  if (t.length < 2) return [];
  const score = (i) => {
    const label = i.label.toLowerCase();
    if (label.startsWith(t)) return 0;
    if (label.split(/[^a-z0-9&]+/).some((w) => w.startsWith(t))) return 1;
    if (label.includes(t)) return 2;
    if ((PAGE_KEYWORDS[i.id] || "").split(" ").some((w) => w.startsWith(t) || t.startsWith(w) && w.length > 2)) return 3;
    return -1;
  };
  return items.map((i) => [i, score(i)]).filter(([, s]) => s >= 0).sort((a, b) => a[1] - b[1]).slice(0, limit).map(([i]) => i);
}
export const PLANNER_FOLDED = TAB_GROUPS["daily-planner"];
const LEAD_OF_PAGE = Object.fromEntries(Object.entries(TAB_GROUPS).flatMap(([lead, pages]) => pages.map((p) => [p, lead])));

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
  const lead = LEAD_OF_PAGE[pageId];
  return lead && items.some((i) => i.id === lead) ? lead : null;
}

// Routes that aren't nav items but belong to one (record pages and editors).
const EXTRA_ROUTES = [
  ["/customers/", "customers"], ["/architects/", "architects"], ["/contacts/", "contacts"], ["/architect-studio/", "architect-studio"], ["/projects/", "projects"], ["/quotes/ws/", "quotes"],
  ["/quotes/builder", "quote-builder"], ["/admin/master-data", "data-centre"], ["/admin/business", "data-centre"],
  ["/admin/custom-fields", "data-centre"], ["/admin/teams", "roles"], ["/admin/roles-permissions", "roles"], ["/admin/access-history", "roles"],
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
