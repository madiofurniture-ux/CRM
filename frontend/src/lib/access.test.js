import { effectiveGrant, grantsFor, specialAccess, rolesOnly, permissionSetsOnly, setEnded, todayIndia, copyAccessFrom,
  isPromoterRole }
  from "@/lib/access";

const NONE = { view: false, create: false, edit: false, delete: false, approve: false, export: false };
const ROLE = { id: "r1", name: "Sales", permissions: [{ module: "leads", ...NONE, view: true, create: true, scope: "own" }] };
const SET = { id: "p1", name: "Stock", kind: "permission_set", special: ["view_cost"],
  permissions: [{ module: "inventory", ...NONE, view: true, scope: "all" }, { module: "leads", ...NONE, view: true, scope: "all" }] };
const OFF = { id: "p2", kind: "permission_set", active: false, permissions: [{ module: "cashbook", ...NONE, view: true, scope: "all" }] };
const roles = [ROLE, SET, OFF];

test("a permission set adds to the Role and the widest scope wins", () => {
  const u = { role: "user", role_id: "r1", permission_set_ids: ["p1", "p2"] };
  expect(effectiveGrant(u, roles, "inventory").view).toBe(true);
  expect(effectiveGrant(u, roles, "leads")).toMatchObject({ view: true, create: true, scope: "all" });
  expect(effectiveGrant(u, roles, "cashbook").view).toBe(false);
  expect(effectiveGrant({ ...u, permission_set_ids: [] }, roles, "leads").scope).toBe("own");
});

test("sets count only on top of a working Role, and a set is never a Role", () => {
  expect(grantsFor({ role_id: "", permission_set_ids: ["p1"] }, roles)).toEqual([]);
  expect(grantsFor({ role_id: "p1" }, roles)).toEqual([]);
  expect(rolesOnly(roles).map((r) => r.id)).toEqual(["r1"]);
  expect(permissionSetsOnly(roles).map((r) => r.id)).toEqual(["p1", "p2"]);
});

test("special access follows the server's answer, else account type and sets", () => {
  expect(specialAccess({ role: "user", special_access: ["run_payroll"] }, roles)).toEqual(["run_payroll"]);
  expect(specialAccess({ role: "accountant" }, roles)).toContain("view_supplier_names");
  expect(specialAccess({ role: "accountant" }, roles)).not.toContain("view_cost");
  expect(specialAccess({ role: "user", can_view_cost: true }, roles)).toEqual(["manage_catalogue"]);   // the old tick: catalogue work only
  expect(specialAccess({ role: "accountant" }, roles)).toContain("manage_catalogue");
  expect(specialAccess({ role: "user", role_id: "r1", permission_set_ids: ["p1"] }, roles)).toEqual(["view_cost"]);
  expect(specialAccess({ role: "user" }, roles)).toEqual([]);
});

test("landing prices and cash count only from a permission set, never a Role", () => {
  const rs = [{ id: "r9", name: "Mgr", special: ["view_cost", "view_cash", "run_payroll"] },
    { id: "p9", name: "Landing prices and cash", kind: "permission_set", special: ["view_cost", "view_cash", "split_payments"] }];
  expect(specialAccess({ role: "user", role_id: "r9" }, rs).sort()).toEqual(["manage_catalogue", "run_payroll"]);
  expect(specialAccess({ role: "user", role_id: "r9", permission_set_ids: ["p9"] }, rs).sort())
    .toEqual(["manage_catalogue", "run_payroll", "split_payments", "view_cash", "view_cost"]);
});


test("a set given until a day counts through that day and not after (permissions.permission_sets_for)", () => {
  const u = { role: "user", role_id: "r1", permission_set_ids: ["p1"], permission_set_until: { p1: "2026-12-20" } };
  expect(grantsFor(u, roles, "2026-12-20").map((g) => g.id)).toEqual(["r1", "p1"]);
  expect(grantsFor(u, roles, "2026-12-21").map((g) => g.id)).toEqual(["r1"]);
  expect(setEnded(u, "p1", "2026-12-21")).toBe(true);
  expect(setEnded({ ...u, permission_set_until: {} }, "p1", "2999-01-01")).toBe(false);
  expect(specialAccess({ ...u, permission_set_until: { p1: "2000-01-01" } }, roles)).not.toContain("view_cost");
});

test("today is India's day", () => {
  expect(todayIndia(new Date("2026-12-17T19:00:00Z"))).toBe("2026-12-18");
  expect(todayIndia(new Date("2026-12-17T18:00:00Z"))).toBe("2026-12-17");
});

test("copy access never copies landing prices and cash, end dates or the account type", () => {
  const plain = { id: "p3", name: "Catalogue", kind: "permission_set", special: ["manage_catalogue"], permissions: [] };
  const from = { role: "admin", role_id: "r1", team_id: "t1", all_divisions: true, permission_set_ids: ["p1", "p3"],
    permission_set_until: { p3: "2999-01-01" } };
  const { fields, skipped } = copyAccessFrom(from, [...roles, plain]);
  expect(fields).toEqual({ role_id: "r1", team_id: "t1", all_divisions: true, permission_set_ids: ["p3"],
    permission_set_until: {} });
  expect(skipped).toEqual(["Stock"]);
  expect(fields.role).toBeUndefined();
});

test("only the Promoter Role's landing-price and cash ticks count, and copying never passes it on", () => {
  const promo = { id: "rp", name: "Promoter", promoter: true, special: ["view_cost", "view_cash", "split_payments"], permissions: [] };
  const plain = { id: "rx", name: "Look-alike", promoter: "yes", special: ["view_cost", "view_cash"], permissions: [] };
  expect(isPromoterRole(promo)).toBe(true);
  expect(isPromoterRole(plain)).toBe(false);
  expect(isPromoterRole({ ...promo, kind: "permission_set" })).toBe(false);
  expect(specialAccess({ role: "user", role_id: "rp" }, [promo])).toEqual(expect.arrayContaining(["view_cost", "view_cash", "split_payments"]));
  expect(specialAccess({ role: "user", role_id: "rx" }, [plain])).not.toContain("view_cost");
  expect(specialAccess({ role: "user", role_id: "rp" }, [{ ...promo, special: [] }])).toEqual([]);
  const { fields, skipped } = copyAccessFrom({ role_id: "rp", permission_set_ids: [] }, [promo]);
  expect(fields.role_id).toBe("");
  expect(skipped).toEqual(["Promoter"]);
});
