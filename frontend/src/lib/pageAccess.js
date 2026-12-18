// Who may open a page, as one pure function of the person, the Roles and the company switches, so the signed-in
// person's menu (context/AuthContext.jsx) and the administrator's "Who can open this" list agree.
import { GATED_MODULES, effectiveGrant } from "@/lib/access";
import { RIDING_SCREENS, isPersonScreen, screenTick } from "@/lib/screens";

// api_hr.py's _can_hr() bypasses the role-permission check entirely for
// role === "admin" OR "accountant" on these two modules specifically — the
// literal-role floor this codebase's HR API has always had, never narrowed
// by the later permissions.py engine. Mirrored here so the UI never shows
// (or hides) an action the backend would answer differently for.
export const HR_ROLE_BYPASS_MODULES = ["payroll", "leave"];

// "leave" and "hr-attendance" are deliberately absent from server.py's ALL_MODULE_IDS — a company
// never gets to switch them off, HR's own admin/accountant/Role grant is the only gate — so
// tenant.enabled_modules (server's effective_enabled_modules, drawn from ALL_MODULE_IDS) can never
// list them. Without this, the enabled_modules check below would reject them for every
// account before the Role grant is even looked at. "payroll" IS in ALL_MODULE_IDS (a company can
// toggle it off) so it keeps going through that check as before.
const TENANT_TOGGLE_EXEMPT_MODULES = ["leave", "hr-attendance"];
// Role modules that are not page ids follow the company switch of the page that shows them: Vendor Orders
// is switched on or off with the "manufacturer-orders" page (server.ALL_MODULE_IDS never lists "vendor-orders").
// Catalogues (and brochure rebranding) are opened by the "Documents & Catalogues" grant, the one the server checks, and
// stay switched on or off with Quotations, the company switch they always followed.
const TENANT_TOGGLE_OF = { "vendor-orders": "manufacturer-orders", documents: "quotes" };

// Pages whose data comes from another module's routes (server.py checks that module): a Role must grant view on it
// as well, or the menu would offer a page whose every request is refused (the accounts login opened Stock Ledger,
// Purchase Orders and Site Survey this way). A list means any one of them.
export const PAGE_MODULES = {
  "stock-ledger": "inventory", "purchase-orders": "inventory", "manufacturer-orders": "vendor-orders",
  "inv-analytics": "inventory", dwsurvey: "quotes", "quote-followups": "quotes", "quote-builder": "quotes",
  pipeline: "quotes", outstanding: ["sales", "invoice-gen", "cashbook"],
};

/** A Role's own grant for a module (no page fallback): admins always; legacy (no role_id) accounts as before. */
export function roleGrants(user, roles, moduleId, action = "view") {
  if (!user || user.role === "admin") return Boolean(user);
  if (!user.role_id) return true;
  return !!effectiveGrant(user, roles, moduleId)[action];
}

/**
 * May this person open the page? `ctx` = { user, roles, tenant, special } (special: the person's special access ids).
 * A list of page ids means any of them (a page several roles share).
 */
export function pageAccess(ctx, pageId) {
  if (Array.isArray(pageId)) return pageId.some((p) => pageAccess(ctx, p));
  const { user, roles, tenant } = ctx;
  const special = ctx.special || [];
  if (!user) return false;
  // No valid Role (and the administrator has not switched the transition off): the server refuses
  // every module, so the screens show none rather than pages that would answer 403.
  if (user.needs_role) return false;
  if (tenant && Array.isArray(tenant.enabled_modules) && !TENANT_TOGGLE_EXEMPT_MODULES.includes(pageId)
    && !tenant.enabled_modules.includes(TENANT_TOGGLE_OF[pageId] || pageId)) return false;
  // The promoters' weekly meeting is for administrators and Partner analytics holders, not a Role grant
  // (backend _is_promoter; docs/PROMOTER_MEETINGS.md).
  if (pageId === "promoter-meetings") return user.role === "admin" || special.includes("view_company_analytics");
  // Email campaigns go out in the company's name to architects: the same people (backend _email_require, docs/EMAIL_CAMPAIGNS.md).
  if (pageId === "email-campaigns") return user.role === "admin" || special.includes("view_company_analytics");
  if (user.role === "admin") return true;
  if (user.role === "accountant" && HR_ROLE_BYPASS_MODULES.includes(pageId)) return true;
  if (pageId === "payroll" && special.includes("run_payroll")) return true;
  if (user.role_id && GATED_MODULES.includes(pageId)) return effectiveGrant(user, roles, pageId).view;
  if (user.role_id && PAGE_MODULES[pageId] && ![].concat(PAGE_MODULES[pageId]).some((m) => roleGrants(user, roles, m))) return false;
  // A screen ticked on the person's Role or one of their permission sets (lib/screens.js).
  if (user.role_id && isPersonScreen(pageId)) {
    const tick = screenTick(user, roles, pageId);
    if (tick !== undefined) return tick;
  }
  if (user.pages == null) return true;
  return Array.isArray(user.pages) && user.pages.includes(pageId);
}

/** A screen riding another module's row that the person's Role hides (and no permission set of theirs shows). */
export function ridingHidden(ctx, id) {
  const { user, roles } = ctx;
  if (!user || user.role === "admin" || !user.role_id || !RIDING_SCREENS.includes(id)) return false;
  return screenTick(user, roles, id) === false;
}

/** May this person open a menu item (a NAV row)? Its page grant, and not hidden by their Role. */
export function screenOpen(ctx, item) {
  if (!item || !pageAccess(ctx, item.perm || item.id)) return false;
  return !ridingHidden(ctx, item.id);
}
