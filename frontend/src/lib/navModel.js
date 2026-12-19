// The modern shell's navigation model: which sidebar section each page lives in, and which pages a
// person is shown. Pure data plus pure functions, so it is unit-tested. It reads lib/nav.js (the one list
// of pages, routes and permissions), so a page added there appears in the sidebar without being listed
// here: an id with no entry falls back to the section of its nav.js `app` group. Visibility is the SAME
// rule the other shells use (role / tenant grant via `canAccess`, admin-only, landing-price-only,
// reversible module flags); hiding a link is never the access control, every API route checks again.
import { NAV } from "@/lib/nav";
import {
  SHOW_DELIVERY, SHOW_INVENTORY, SHOW_FINANCE, SHOW_REPORTS, SHOW_RECORD_CHAIN, SHOW_INCENTIVES,
} from "@/lib/featureFlags";

export const ITEM_FLAG = {
  projects: SHOW_DELIVERY, dwsurvey: SHOW_DELIVERY, outstanding: SHOW_DELIVERY, service: SHOW_DELIVERY,
  inventory: SHOW_INVENTORY, "stock-ledger": SHOW_INVENTORY, "purchase-orders": SHOW_INVENTORY, "goods-receipts": SHOW_INVENTORY, "stock-counts": SHOW_INVENTORY, "stock-transfers": SHOW_INVENTORY,
  "map-materials": SHOW_INVENTORY, "product-sets": SHOW_INVENTORY, "manufacturer-orders": SHOW_INVENTORY, procurement: SHOW_INVENTORY, "inv-analytics": SHOW_INVENTORY,
  "invoice-gen": SHOW_FINANCE, "accounts-home": SHOW_FINANCE, petty: SHOW_FINANCE, cashbook: SHOW_FINANCE, "project-pnl": SHOW_FINANCE,
  "finance-payments": SHOW_FINANCE, expenses: SHOW_FINANCE, pnl: SHOW_FINANCE,
  incentives: SHOW_INCENTIVES, reports: SHOW_REPORTS, executive: SHOW_REPORTS, "record-chain": SHOW_RECORD_CHAIN,
};

// Sections in display order, set from how the sales and accounts teams actually use the CRM (production request
// logs, Oct 2026: Home / follow-ups, leads, Store Walk stock search, quotations, tasks and the daily planner for sales;
// outstanding, tax invoices, payments, money requests and cashbooks for accounts). "My Day" comes first for everyone,
// then selling, then orders and delivery, then the accounts desk; occasional tools (catalogues, stock, reports, people,
// setup) come after. A person only sees the sections they can open, so an accounts login gets My Day → Accounts.
// `ids` fixes the order inside a section (most used first). Every page is in exactly one section.
export const SECTIONS = [
  { id: "today", label: "My Day", ids: ["dashboard", "approvals", "daily-planner", "start-here"] },
  { id: "sell", label: "Sales", ids: ["quotes", "store-walk", "visitors", "leads", "quote-followups", "calls", "whatsapp", "whatsapp-campaigns", "email-campaigns",
    "contacts", "customers", "architects", "deals", "forecast", "pipeline", "quote-builder"] },
  { id: "stock", label: "Stock & Purchasing", ids: ["inventory", "purchase-orders", "goods-receipts", "stock-transfers", "product-sets", "map-materials", "stock-ledger", "stock-counts", "inv-analytics"] },
  { id: "orders", label: "Orders & Delivery", ids: ["sales", "delivery-challans", "projects", "dwsurvey", "service",
    "procurement", "manufacturer-orders"] },
  { id: "accounts", label: "Accounts", ids: ["accounts-home", "outstanding", "invoice-gen", "eway-bills", "finance-payments", "bill-matching", "doc-inbox", "expenses", "cashbook", "petty", "pnl",
    "project-pnl", "incentives", "payroll"] },
  { id: "catalogue", label: "Catalogues & Studio", ids: ["catalogues", "virtual-catalogue", "architect-studio", "vendor-brochures", "samples"] },
  { id: "insights", label: "Reports", ids: ["pulse", "sales-charts", "sales-tracker", "analytics", "reports", "executive", "record-chain"] },
  { id: "people", label: "People & Admin", ids: ["attendance", "discussions", "promoter-meetings", "roles", "audit-trail", "recycle-bin", "greetings"] },
  { id: "setup", label: "Setup", ids: ["forms", "workflows", "flows", "data-centre", "go-live", "staff-import", "data-check"] },
];

// Sections folded until the person opens them (their choice is remembered): used weekly, not daily.
export const FOLDED_BY_DEFAULT = ["insights", "people", "setup"];

// Pages that still exist and still route, but aren't their own sidebar entry. Daily Planner, Tasks, Meet
// Planner, Lead Follow-ups and Work Scheduler are one workflow — planning the day, for yourself or (Work
// Scheduler) for the team — so a separate sidebar row for each felt like five clicks for one job. Alerts
// folds all the way in as a Daily Planner panel; the other four stay full pages (Tasks and Meet Planner are
// full create/edit/manage screens, not just a "due today" view) reached from Daily Planner's PlannerTabs
// strip instead of their own sidebar row. Not a permission check — someone who opens the link, or has one
// as their saved landing page, still reaches the page itself.
export const HIDDEN_FROM_SIDEBAR = ["alerts", "tasks", "meetplan", "followups", "work-schedule"];

// The phone / tablet bottom bar (Salesforce-style: a few tabs per role, everything else under Menu).
// 1. An admin can pick a Role's phone tabs on Roles & Permissions (role.mobile_tabs, up to four).
// 2. Otherwise the tab set that fits what the person opens: owners (admin) get Home, Approvals, Quotes, Outstanding;
//    sales Home, Leads, Store walk, Quotes; accounts Home, Outstanding, Invoices, Payments; stock Home, Stock,
//    Goods in, Transfers; delivery Home, Orders, Challans, Service. The set with most pages the person may open wins.
// 3. Short of four, the rest come from QUICK_IDS.
export const TAB_SETS = {
  owner: ["dashboard", "approvals", "quotes", "outstanding"],
  sales: ["dashboard", "leads", "store-walk", "quotes"],
  accounts: ["dashboard", "outstanding", "invoice-gen", "finance-payments"],
  stock: ["dashboard", "inventory", "goods-receipts", "stock-transfers"],
  delivery: ["dashboard", "sales", "delivery-challans", "service"],
};
export const QUICK_IDS = ["dashboard", "leads", "store-walk", "quotes", "outstanding", "invoice-gen", "finance-payments",
  "inventory", "sales", "expenses", "tasks", "projects", "daily-planner"];
export const QUICK_LABELS = {
  dashboard: "Home", "store-walk": "Store walk", "invoice-gen": "Invoices", "finance-payments": "Payments",
  expenses: "Requests", "daily-planner": "My day", quotes: "Quotes", approvals: "Approvals", inventory: "Stock",
  "goods-receipts": "Goods in", "stock-transfers": "Transfers", sales: "Orders", "delivery-challans": "Challans",
  service: "Service",
};
export const MAX_PHONE_TABS = 4;

/** Up to `n` bottom-bar pages for this person: their Role's own phone tabs if an admin picked them, else the tab set
 * that fits what they open (TAB_SETS), topped up from QUICK_IDS. Only pages the person may open. */
export function quickItems(isVisible, n = MAX_PHONE_TABS, nav = NAV, { roleTabs = [], isAdmin = false } = {}) {
  const byId = Object.fromEntries(nav.map((i) => [i.id, i]));
  const ok = (id) => Boolean(byId[id]) && isVisible(byId[id]);
  const pick = (ids) => [...new Set(ids)].filter(ok).slice(0, n);
  let ids = pick(Array.isArray(roleTabs) ? roleTabs : []);
  if (!ids.length) {
    const order = isAdmin ? ["owner", "sales", "accounts", "stock", "delivery"] : ["sales", "accounts", "stock", "delivery"];
    let best = order[0];
    order.forEach((k) => { if (pick(TAB_SETS[k]).length > pick(TAB_SETS[best]).length) best = k; });
    ids = pick([...TAB_SETS[best], ...QUICK_IDS]);
  }
  return ids.map((id) => ({ ...byId[id], short: QUICK_LABELS[id] || byId[id].label }));
}

// nav.js `app` group -> section, for a page that is not listed above.
const APP_SECTION = { overview: "today", sell: "sell", deliver: "orders", stock: "stock", money: "accounts",
  relations: "sell", command: "setup" };

const BY_ID = {};
SECTIONS.forEach((s) => s.ids.forEach((id) => { BY_ID[id] = s.id; }));

export const sectionOf = (item) => (item ? BY_ID[item.id] || APP_SECTION[item.app] || "setup" : "setup");
export const sectionLabel = (id) => (SECTIONS.find((s) => s.id === id) || {}).label || "";

/** The pages a person may open, grouped: [{id, label, items}]; empty sections are left out. */
export function buildSections(isVisible, nav = NAV) {
  const byId = Object.fromEntries(nav.map((n) => [n.id, n]));
  const placed = new Set(HIDDEN_FROM_SIDEBAR);
  const out = SECTIONS.map((s) => {
    const items = s.ids.map((id) => byId[id]).filter((i) => i && isVisible(i));
    items.forEach((i) => placed.add(i.id));
    return { id: s.id, label: s.label, items };
  });
  // Anything in nav.js that no section lists still shows, in its app group's section.
  nav.filter((i) => !placed.has(i.id) && isVisible(i)).forEach((i) => {
    out.find((s) => s.id === sectionOf(i)).items.push(i);
  });
  return out.filter((s) => s.items.length);
}

/** The visibility rule shared with the other shells. */
export function makeVisible({ user, canAccess, canOpen, canSeeCost }) {
  return (item) => {
    if (item.id in ITEM_FLAG && !ITEM_FLAG[item.id]) return false;
    if (item.adminOnly && user?.role !== "admin") return false;
    if (item.costOnly && !canSeeCost) return false;
    return Boolean((canOpen ? canOpen(item) : canAccess(item.perm || item.id)));
  };
}
