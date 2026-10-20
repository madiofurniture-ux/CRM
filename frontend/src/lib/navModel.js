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
  inventory: SHOW_INVENTORY, "stock-ledger": SHOW_INVENTORY, "purchase-orders": SHOW_INVENTORY,
  "manufacturer-orders": SHOW_INVENTORY, "inv-analytics": SHOW_INVENTORY,
  "invoice-gen": SHOW_FINANCE, petty: SHOW_FINANCE, cashbook: SHOW_FINANCE, "project-pnl": SHOW_FINANCE,
  "finance-payments": SHOW_FINANCE, expenses: SHOW_FINANCE, pnl: SHOW_FINANCE,
  incentives: SHOW_INCENTIVES, reports: SHOW_REPORTS, executive: SHOW_REPORTS, "record-chain": SHOW_RECORD_CHAIN,
};

// Sections in display order: the order a customer opportunity travels and the sales team's data is made and used
//   lead captured -> follow-up -> customer -> opportunity -> quotation -> order -> project -> delivery -> after-sales,
// with stock, finance, insight, people and setup supporting it (and kept lower, so daily sales work is nearest the top).
// `ids` fixes the order inside a section. Only existing pages are listed; each page is in exactly one section.
// Purchase orders live under Stock & Procurement, manufacturer orders under Projects & Orders (one primary place each).
// This is a workflow-based recommendation, not a measured usage ranking.
export const SECTIONS = [
  { id: "dashboard", label: "Dashboard", ids: ["dashboard", "daily-planner", "alerts", "sales-tracker"] },
  { id: "leads", label: "Lead Management", ids: ["leads", "followups", "calls", "tasks", "visitors"] },
  { id: "customers", label: "Customers", ids: ["customers", "architects", "meetplan"] },
  { id: "opportunities", label: "Sales Opportunities", ids: ["pipeline"] },
  { id: "quotations", label: "Quotations", ids: ["quotes", "quote-builder", "quote-followups", "sales"] },
  { id: "catalogue", label: "Architect Studio & Catalogue", ids: ["architect-studio", "virtual-catalogue", "catalogues", "vendor-brochures"] },
  { id: "projects", label: "Projects & Orders", ids: ["projects", "dwsurvey", "manufacturer-orders"] },
  { id: "aftersales", label: "After-Sales Service", ids: ["service"] },
  { id: "stock", label: "Stock & Procurement", ids: ["inventory", "stock-ledger", "purchase-orders", "inv-analytics"] },
  { id: "finance", label: "Finance", ids: ["invoice-gen", "finance-payments", "outstanding", "petty", "expenses", "cashbook", "pnl",
    "project-pnl", "incentives", "payroll"] },
  { id: "insights", label: "Insights & Reports", ids: ["analytics", "reports", "executive", "record-chain"] },
  { id: "people", label: "People & Administration", ids: ["roles", "attendance", "discussions", "audit-trail"] },
  { id: "setup", label: "Setup", ids: ["setup", "platform", "forms", "workflows", "flows", "data-centre", "go-live"] },
];

// nav.js `app` group -> section, for a page that is not listed above.
const APP_SECTION = { overview: "dashboard", sell: "leads", deliver: "projects", stock: "stock", money: "finance",
  relations: "customers", command: "setup" };

const BY_ID = {};
SECTIONS.forEach((s) => s.ids.forEach((id) => { BY_ID[id] = s.id; }));

export const sectionOf = (item) => (item ? BY_ID[item.id] || APP_SECTION[item.app] || "setup" : "setup");
export const sectionLabel = (id) => (SECTIONS.find((s) => s.id === id) || {}).label || "";

/** The pages a person may open, grouped: [{id, label, items}]; empty sections are left out. */
export function buildSections(isVisible, nav = NAV) {
  const byId = Object.fromEntries(nav.map((n) => [n.id, n]));
  const placed = new Set();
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
export function makeVisible({ user, tenant, canAccess, canSeeCost }) {
  return (item) => {
    if (item.id in ITEM_FLAG && !ITEM_FLAG[item.id]) return false;
    if (item.adminOnly && user?.role !== "admin") return false;
    // Platform → Customers is the operator's own console (server-enforced too).
    if (item.ownerOnly && !tenant?.is_platform_owner) return false;
    if (item.costOnly && !canSeeCost) return false;
    return Boolean(canAccess(item.perm || item.id));
  };
}
