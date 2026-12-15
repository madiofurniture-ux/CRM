import { pageAccess, screenOpen, ridingHidden } from "@/lib/pageAccess";
import { screenTick, PERSON_SCREENS, RIDING_SCREENS } from "@/lib/screens";
import { whoCanOpen } from "@/components/WhoCanOpen";
import { NAV } from "@/lib/nav";

const VIEW = { view: true, create: false, edit: false, delete: false, approve: false, export: false, scope: "own" };
const role = (screens = {}) => ({ id: "r1", name: "ZZ Sales", kind: "role", active: true, screens,
  permissions: [{ module: "quotes", ...VIEW }, { module: "leads", ...VIEW }] });
const set = (screens) => ({ id: "s1", name: "ZZ Extra", kind: "permission_set", active: true, permissions: [], screens });
const person = (extra = {}) => ({ id: "u1", username: "zz", name: "ZZ One", role: "user", role_id: "r1", pages: ["dashboard"], ...extra });
const nav = (id) => NAV.find((n) => n.id === id);
const ctx = (user, roles) => ({ user, roles, tenant: null, special: [] });

test("with no ticks, every screen opens exactly as before", () => {
  const u = person();
  expect(pageAccess(ctx(u, [role()]), "dashboard")).toBe(true);
  expect(pageAccess(ctx(u, [role()]), "pnl")).toBe(false);
  expect(screenOpen(ctx(u, [role()]), nav("deals"))).toBe(true);
  expect(screenTick(u, [role()], "dashboard")).toBeUndefined();
});

test("a Role can hide a screen that rides a module, and a permission set shows it again", () => {
  const u = person({ permission_set_ids: ["s1"] });
  expect(screenOpen(ctx(u, [role({ deals: false })]), nav("deals"))).toBe(false);
  expect(ridingHidden(ctx(u, [role({ deals: false })]), "deals")).toBe(true);
  expect(screenOpen(ctx(u, [role({ deals: false }), set({ deals: true })]), nav("deals"))).toBe(true);
  // a tick never opens what the module row does not: Goods Receipts needs Stock
  expect(screenOpen(ctx(u, [role(), set({ "goods-receipts": true })]), nav("goods-receipts"))).toBe(false);
});

test("once a person's own ticks have moved, the Role and sets decide those screens", () => {
  const moved = person({ screens_in_sets: true, permission_set_ids: ["s1"] });
  expect(pageAccess(ctx(moved, [role()]), "dashboard")).toBe(false);                     // own tick no longer counts
  expect(pageAccess(ctx(moved, [role(), set({ dashboard: true })]), "dashboard")).toBe(true);
  expect(pageAccess(ctx(moved, [role({ alerts: true })]), "alerts")).toBe(true);
  expect(pageAccess(ctx(person(), [role({ dashboard: false })]), "dashboard")).toBe(false);
  // Stock Ledger still needs View on Stock, ticked or not
  expect(pageAccess(ctx(moved, [role({ "stock-ledger": true })]), "stock-ledger")).toBe(false);
});

test("administrators are never limited by ticks", () => {
  const boss = person({ role: "admin" });
  expect(screenOpen(ctx(boss, [role({ deals: false })]), nav("deals"))).toBe(true);
  expect(pageAccess(ctx(boss, [role({ pnl: false })]), "pnl")).toBe(true);
});

test("who can open a screen names what gives it", () => {
  const users = [person(), person({ id: "u2", username: "zz2", name: "ZZ Two", pages: [] }), person({ id: "u3", username: "boss", name: "ZZ Boss", role: "admin" }),
    person({ id: "u4", username: "off", name: "ZZ Off", active: false })];
  const rows = whoCanOpen(users, [role()], null, nav("dashboard"));
  expect(rows.map((r) => [r.username, r.why])).toEqual([["boss", "Administrator"], ["zz", "Their own tick on Users & access"]]);
  const deals = whoCanOpen(users, [role()], null, nav("deals"));
  expect(deals.find((r) => r.username === "zz2").why).toBe("Role ZZ Sales: View on Quotations");
});

test("every tickable screen is on the menu", () => {
  for (const id of [...RIDING_SCREENS, ...PERSON_SCREENS]) expect(nav(id)).toBeTruthy();
});
