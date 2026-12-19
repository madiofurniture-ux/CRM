// How access is decided, in one place for every screen (docs/ROLE_ACCESS.md "How access is decided").
// Mirrors backend/permissions.py: a Role is a person's base access; permission sets (kind "permission_set") add to it
// and never take away; special access is a short list of field / job rights a module tick can't express.

// The modules a Role or permission set grants (server.py ROLE_MODULES; a test keeps them equal). Every one of them
// is also a screen the app follows the matrix for, instead of the person's old page ticks.
export const MODULES = [
  "leads", "customers", "quotes", "sales", "inventory",
  "visitors", "architects", "tasks", "invoice-gen", "meetplan", "petty", "calls", "analytics",
  "commissions", "cashbook", "record-contacts", "documents", "discussions", "projects",
  "payroll", "leave", "hr-attendance", "whatsapp", "vendor-orders",
];
export const GATED_MODULES = MODULES;

export const MODULE_LABELS = {
  leads: "Leads", customers: "Customers", quotes: "Quotations", sales: "Sales Orders", inventory: "Stock & Purchasing",
  visitors: "Visitors", architects: "Architects", tasks: "Tasks", "invoice-gen": "Tax Invoices", meetplan: "Meet Planner",
  petty: "Petty Cash", calls: "Call Log", analytics: "Analytics", commissions: "Incentives", cashbook: "Wallets & Cashbooks",
  "record-contacts": "Contacts on records", documents: "Documents & Catalogues", discussions: "Discussion Board",
  projects: "Projects", payroll: "Payroll", leave: "Leave", "hr-attendance": "Attendance (others)", whatsapp: "WhatsApp Inbox",
  "vendor-orders": "Vendor Orders",
};

// Groups for the matrix, so it reads like Salesforce's object settings rather than one long list.
export const MODULE_GROUPS = [
  { label: "Sales", modules: ["visitors", "leads", "calls", "quotes", "sales", "customers", "architects", "record-contacts", "whatsapp"] },
  { label: "Delivery & stock", modules: ["projects", "inventory", "vendor-orders", "documents"] },
  { label: "Finance", modules: ["invoice-gen", "cashbook", "petty", "commissions", "analytics"] },
  { label: "Work & people", modules: ["tasks", "meetplan", "discussions", "payroll", "leave", "hr-attendance"] },
];

export const ACTIONS = ["view", "create", "edit", "delete", "approve", "export"];
export const SCOPES = ["own", "team", "all"];
export const SCOPE_LABELS = { own: "Own records only", team: "Their team's", all: "Everyone's" };

// permissions.py SPECIAL_ACCESS (GET /access/catalog gives the same list).
export const SPECIAL_ACCESS = [
  { id: "view_cost", label: "See landing prices and margins", hint: "Stock, quotations and purchase orders" },
  { id: "view_supplier_names", label: "See supplier names", hint: "Vendors, stock, manufacturer orders, project partners" },
  { id: "view_project_money", label: "See project money", hint: "Cost, margin, incentive and petty-cash budget" },
  { id: "run_payroll", label: "Run payroll", hint: "Everyone's salary" },
  { id: "manage_attendance", label: "Manage attendance", hint: "Everyone's board, muster and routes" },
  { id: "convert_quotes", label: "Convert quotations to sales", hint: "Convert to sale on a quotation (admins always can)" },
  { id: "amend_sales", label: "Amend sales orders", hint: "Change a converted order's lines, quantities and prices, with a record of each change (admins always can)" },
  { id: "view_company_analytics", label: "Partner analytics", hint: "Company-wide dashboards with sales and collections, read-only (promoters / partners)" },
  { id: "split_payments", label: "Set payment split", hint: "How a sales order's full value is paid, by bank and in cash (admins always can)" },
  { id: "view_cash", label: "See cash amounts", hint: "Cash parts of payments, the payment split, cashbook and other privacy-masked figures" },
  { id: "manage_catalogue", label: "Catalogue work", hint: "Product pictures, documents and details in the virtual catalogue, without landing prices" },
];
// permissions.py GUARDED_SPECIAL: landing prices and cash only from a permission set given by name, never from a Role,
// an account type or the person's old "Can see landing price" tick (owner, Dec 16 2026: audits).
export const GUARDED_SPECIAL = ["view_cost", "view_cash", "split_payments"];
// permissions.py CATALOGUE_FROM_COST: a landing-price tick that stopped counting keeps the catalogue work it opened.
export const CATALOGUE_FROM_COST = "manage_catalogue";
export const SPECIAL_LABELS = Object.fromEntries(SPECIAL_ACCESS.map((s) => [s.id, s.label]));
// Account types that carry special access of their own (permissions.py ACCOUNT_TYPE_SPECIAL).
export const ACCOUNT_TYPE_SPECIAL = {
  accountant: ["view_supplier_names", "view_project_money", "run_payroll", "manage_attendance", "manage_catalogue"],
};

export const isPermissionSet = (r) => r?.kind === "permission_set";
// permissions.is_promoter_role: the company's Promoter Role (flagged by the server alone), the one Role whose
// landing-price and cash ticks count. They are switches an administrator flips on People & access.
export const isPromoterRole = (r) => !!r && !isPermissionSet(r) && r.promoter === true;
export const rolesOnly = (roles) => (roles || []).filter((r) => !isPermissionSet(r));
export const permissionSetsOnly = (roles) => (roles || []).filter(isPermissionSet);

const RANK = { own: 0, team: 1, all: 2 };

/** The person's Role plus their switched-on permission sets (sets count only on top of a working Role). */
/** Today in India (the business's clock), YYYY-MM-DD: permissions.today_ist. */
export function todayIndia(now = new Date()) {
  return new Date(now.getTime() + 330 * 60000).toISOString().slice(0, 10);
}

/** The last day a permission set counts for this person, or "" (permissions.set_until). */
export function setUntil(user, setId) {
  const v = (user?.permission_set_until || {})[setId];
  return typeof v === "string" ? v : "";
}

/** True once the set's last day is behind us (permissions.set_ended). */
export function setEnded(user, setId, today = todayIndia()) {
  const until = setUntil(user, setId);
  return !!until && until < today;
}

export function grantsFor(user, roles, today = todayIndia()) {
  if (!user?.role_id) return [];
  const role = (roles || []).find((r) => r.id === user.role_id && !isPermissionSet(r) && r.active !== false);
  if (!role) return [];
  const ids = user.permission_set_ids || [];
  return [role, ...(roles || []).filter((r) => ids.includes(r.id) && isPermissionSet(r) && r.active !== false
    && !setEnded(user, r.id, today))];
}

/** "Copy access from" (Salesforce: clone a user; Dynamics: copy security roles): what to put on the edit form so the
 * new person gets the same Role, permission sets, team and divisions as `from`. Never copies a permission set that
 * shows landing prices or cash (the owner gives those by name), nor end dates, the account type or anything else. */
export function copyAccessFrom(from, roles) {
  const guarded = new Set(GUARDED_SPECIAL);
  const sets = (from?.permission_set_ids || []).map((id) => (roles || []).find((r) => r.id === id)).filter(Boolean);
  const skipped = sets.filter((s) => (s.special || []).some((k) => guarded.has(k)));
  // The Promoter Role can show landing prices and cash too: it is given by name ("Make promoter"), never copied.
  const promoterRole = (roles || []).find((r) => r.id === from?.role_id && isPromoterRole(r));
  return {
    fields: {
      role_id: promoterRole ? "" : (from?.role_id || ""),
      team_id: from?.team_id || "",
      all_divisions: !!from?.all_divisions,
      permission_set_ids: sets.filter((s) => !skipped.includes(s)).map((s) => s.id),
      permission_set_until: {},
    },
    skipped: [...(promoterRole ? [promoterRole.name || "Promoter"] : []), ...skipped.map((s) => s.name || s.id)],
  };
}

/** permissions.effective_permission: every action any grant ticks, and the widest scope among those that open it. */
// A module split off another one: a Role with no row of its own reads the older module's row (permissions.py
// MODULE_FALLBACK), so the split changed nobody's access.
export const MODULE_FALLBACK = { "vendor-orders": "inventory" };

export function effectiveGrant(user, roles, module) {
  const out = { view: false, create: false, edit: false, delete: false, approve: false, export: false, scope: "own" };
  let widest = null;
  for (const g of grantsFor(user, roles)) {
    const own = (g.permissions || []).find((x) => x.module === module);
    const p = own || (MODULE_FALLBACK[module] && (g.permissions || []).find((x) => x.module === MODULE_FALLBACK[module]));
    if (!p) continue;
    let any = false;
    for (const a of ACTIONS) { if (p[a]) { out[a] = true; any = true; } }
    const s = p.scope || "own";
    if (any && (widest == null || RANK[s] > RANK[widest])) widest = s;
  }
  out.scope = widest || "own";
  return out;
}

/** permissions.special_access, for a screen that has no answer from the server yet. */
export function specialAccess(user, roles) {
  if (!user || user.active === false) return [];
  if (Array.isArray(user.special_access)) return user.special_access;
  if (user.role === "admin") return SPECIAL_ACCESS.map((s) => s.id);
  const out = new Set(ACCOUNT_TYPE_SPECIAL[user.role] || []);
  if (user.can_view_cost) out.add(CATALOGUE_FROM_COST);
  for (const g of grantsFor(user, roles)) {
    const guardedOk = isPermissionSet(g) || isPromoterRole(g);
    (g.special || []).forEach((k) => { if (guardedOk || !GUARDED_SPECIAL.includes(k)) out.add(k); });
    if (!guardedOk && (g.special || []).includes("view_cost")) out.add(CATALOGUE_FROM_COST);
  }
  return [...out];
}
