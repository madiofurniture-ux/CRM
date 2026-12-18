/**
 * Everyday pages first, the rest under "More" (docs/NAVIGATION.md "Everyday pages and More", Dec 2026).
 * Jags: "a lot of menu options or screens that are not used quite regularly ... make use of CRM easy for the team".
 * Each menu shows the pages the team opens every day; the occasional ones sit one tap away under "More" in the same
 * section, and the menu search still finds every page. Nothing is removed and no access changes: this only decides
 * which of the pages a person may open are listed first.
 *
 * Two inputs decide "everyday":
 *  - EVERYDAY: the pages the whole team uses daily (live use, Dec 11-18 2026, and the Oct 2026 request logs).
 *  - The person's own habits: a page they opened on 3 or more days in the last 30 joins their everyday list in this
 *    browser, so an accounts person who files e-way bills daily sees E-way Bills without asking anyone.
 * The page you are on is always listed. A section whose pages are all occasional for this person shows them all.
 *
 * Salesforce does the same with each app's nav items (the admin sets them per app, people add their own with
 * "Personalize your nav bar", the rest live in the App Launcher); Dynamics 365 with a role's site map plus the
 * "Recent" and "Pinned" lists. Here the admin needs to set nothing: roles already trim the list, and use does the rest.
 */
export const EVERYDAY = new Set([
  // My Day
  "dashboard", "approvals", "daily-planner",
  // Sales
  "quotes", "store-walk", "visitors", "leads", "contacts", "catalogues", "architect-studio",
  // Stock & Buying
  "inventory", "purchase-orders", "goods-receipts", "stock-transfers",
  // Orders & Delivery
  "sales", "delivery-challans", "projects", "service",
  // Accounts
  "accounts-home", "outstanding", "invoice-gen", "finance-payments", "expenses", "cashbook", "doc-inbox",
  // Reports, people, setup
  "sales-charts", "pulse", "attendance", "discussions", "promoter-meetings", "roles", "workflows", "data-centre",
]);

const USE_KEY = "madio.nav.use";
const DAY = 24 * 60 * 60 * 1000;
export const REGULAR_DAYS = 3;          // opened on this many different days...
export const REGULAR_WINDOW = 30;       // ...within this many days makes a page one of yours

const dayOf = (t) => Math.floor(t / DAY);

function readUse() {
  try {
    const v = JSON.parse(window.localStorage.getItem(USE_KEY) || "{}");
    return v && typeof v === "object" && !Array.isArray(v) ? v : {};
  } catch { return {}; }
}

/** Note that page `id` was opened today. Kept per browser as day numbers, at most one per day, last 30 days. */
export function recordUse(id, now = Date.now()) {
  if (!id || typeof id !== "string") return;
  try {
    const use = readUse();
    const today = dayOf(now);
    const days = (Array.isArray(use[id]) ? use[id] : []).filter((d) => Number.isInteger(d) && today - d < REGULAR_WINDOW);
    if (!days.includes(today)) days.push(today);
    use[id] = days.slice(-REGULAR_WINDOW);
    // Drop pages not opened for a month, so the record stays small.
    Object.keys(use).forEach((k) => {
      if (!Array.isArray(use[k]) || !use[k].some((d) => today - d < REGULAR_WINDOW)) delete use[k];
    });
    window.localStorage.setItem(USE_KEY, JSON.stringify(use));
  } catch { /* a per-browser convenience only */ }
}

/** The pages this person opened on REGULAR_DAYS or more days in the last REGULAR_WINDOW days. */
export function myRegulars(now = Date.now()) {
  const today = dayOf(now);
  const out = new Set();
  Object.entries(readUse()).forEach(([id, days]) => {
    if (Array.isArray(days) && days.filter((d) => Number.isInteger(d) && today - d < REGULAR_WINDOW).length >= REGULAR_DAYS) out.add(id);
  });
  return out;
}

/** Is page `id` listed first for this person? */
export const isEveryday = (id, regulars = new Set(), currentId = null) => EVERYDAY.has(id) || regulars.has(id) || id === currentId;

/** Split a section's `items` (in menu order) into the ones listed first and the ones under "More". Order is kept.
 * When nothing in the section is everyday for this person, everything is listed (a More with nothing above it helps no one). */
export function splitEveryday(items, { regulars = new Set(), currentId = null } = {}) {
  const main = [];
  const more = [];
  (items || []).forEach((i) => ((isEveryday(i.id, regulars, currentId) ? main : more).push(i)));
  if (!main.length) return { main: more, more: [] };
  return { main, more };
}
