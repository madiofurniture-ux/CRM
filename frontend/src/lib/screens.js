// Screen ticks on Roles and permission sets (docs/ROLE_ACCESS.md "Screens on a Role"). backend/screens.py holds the
// same two lists; backend/tests/test_screens.py keeps them equal to the menu in lib/nav.js.
//
// RIDING screens open through another module's row (Deals rides Quotations). A Role can hide one; a permission set
// can show it again. The module row still decides the data, so a tick never opens more than the row does.
// PERSON screens open through each person's own "Other pages" ticks until those ticks have moved into a permission
// set of their own (users.screens_in_sets). A Role or set can then tick them on or off for a whole group.
// A tick is a menu and route matter only: the server checks the module behind every request either way.
import { grantsFor } from "@/lib/access";

export const RIDING_SCREENS = [
  "sales-dashboard", "sales-charts", "pulse", "sales-tracker", "followups", "whatsapp-campaigns", "deals", "store-walk",
  "catalogues", "architect-studio", "virtual-catalogue", "vendor-brochures", "delivery-challans", "service",
  "feedback", "goods-receipts", "stock-counts", "stock-transfers", "map-materials", "product-sets", "samples", "procurement",
  "accounts-home", "tally", "bill-matching", "doc-inbox", "eway-bills", "contacts", "work-schedule", "forecast",
];
export const PERSON_SCREENS = [
  "dashboard", "alerts", "approvals", "pipeline", "quote-builder", "quote-followups", "dwsurvey", "outstanding",
  "stock-ledger", "purchase-orders", "manufacturer-orders", "inv-analytics", "expenses", "pnl", "project-pnl",
  "incentives", "finance-payments", "executive", "reports", "daily-planner", "attendance", "data-centre",
  "record-chain",
];
export const TICKABLE_SCREENS = [...RIDING_SCREENS, ...PERSON_SCREENS];
export const isRiding = (id) => RIDING_SCREENS.includes(id);
export const isPersonScreen = (id) => PERSON_SCREENS.includes(id);

/**
 * What the ticks say about one screen for one person: true (open it), false (keep it closed) or undefined (no tick:
 * as before ticks existed). A permission set's tick wins over the Role's, because sets only add.
 */
export function screenTick(user, roles, id) {
  const grants = grantsFor(user, roles);
  if (!grants.length) return undefined;
  const [role, ...sets] = grants;
  const from = sets.find((s) => s.screens?.[id] === true);
  if (from) return true;
  const own = role.screens?.[id];
  if (typeof own === "boolean") return own;
  if (user.screens_in_sets && isPersonScreen(id)) return false;
  return undefined;
}

/** Where a person's tick for a screen comes from, for the "Who can open this" list. */
export function screenTickSource(user, roles, id) {
  const grants = grantsFor(user, roles);
  if (!grants.length) return null;
  const [role, ...sets] = grants;
  const set = sets.find((s) => s.screens?.[id] === true);
  if (set) return { kind: "set", name: set.name };
  if (typeof role.screens?.[id] === "boolean") return { kind: "role", name: role.name, on: role.screens[id] };
  if (isPersonScreen(id)) return user.screens_in_sets ? { kind: "none" } : { kind: "pages" };
  return null;
}
