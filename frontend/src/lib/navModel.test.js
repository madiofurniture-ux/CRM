import { NAV } from "@/lib/nav";
import {
  FOLDED_BY_DEFAULT, HIDDEN_FROM_SIDEBAR, SECTIONS, buildSections, makeVisible, quickItems, sectionLabel, sectionOf,
} from "@/lib/navModel";

const all = () => true;
const ids = (sections) => sections.flatMap((s) => s.items.map((i) => i.id));

test("every page in nav.js is in exactly one sidebar section, except the ones deliberately folded elsewhere", () => {
  const shown = ids(buildSections(all));
  const expected = NAV.map((n) => n.id).filter((id) => !HIDDEN_FROM_SIDEBAR.includes(id));
  expect(shown.sort()).toEqual(expected.sort());
  expect(new Set(shown).size).toBe(shown.length);
});

test("a page folded into another screen still exists in nav.js (it still routes) but never appears twice", () => {
  HIDDEN_FROM_SIDEBAR.forEach((id) => expect(NAV.some((n) => n.id === id)).toBe(true));
  expect(ids(buildSections(all))).not.toEqual(expect.arrayContaining(HIDDEN_FROM_SIDEBAR));
});

test("the sections come in daily-use order, and the section lists only name real pages", () => {
  expect(SECTIONS.map((s) => s.label)).toEqual(["My Day", "Sales", "Stock & Purchasing", "Orders & Delivery", "Accounts",
    "Catalogues & Studio", "Reports", "People & Admin", "Setup"]);
  const known = new Set(NAV.map((n) => n.id));
  SECTIONS.forEach((s) => s.ids.forEach((id) => expect(known.has(id)).toBe(true)));
  expect(sectionOf(NAV.find((n) => n.id === "architect-studio"))).toBe("catalogue");
  expect(sectionOf(NAV.find((n) => n.id === "store-walk"))).toBe("sell");
  expect(sectionLabel("accounts")).toBe("Accounts");
  expect(FOLDED_BY_DEFAULT.every((id) => SECTIONS.some((s) => s.id === id))).toBe(true);
});

test("a page nobody listed still appears, in its app group's section", () => {
  const extra = { id: "brand-new", app: "deliver", to: "/new", label: "New page" };
  const sections = buildSections(all, [...NAV, extra]);
  expect(sections.find((s) => s.id === "orders").items.map((i) => i.id)).toContain("brand-new");
  expect(sectionOf({ id: "zzz", app: "nonsense" })).toBe("setup");
});

test("empty sections are left out and only visible pages are listed", () => {
  const onlyLeads = buildSections((i) => i.id === "leads");
  expect(onlyLeads.map((s) => s.id)).toEqual(["sell"]);
  expect(ids(onlyLeads)).toEqual(["leads"]);
});

describe("makeVisible: the same rule the other shells use (the server checks again on every call)", () => {
  const item = (over) => ({ id: "x", ...over });
  const rule = (o) => makeVisible({ user: { role: "user" }, canAccess: () => true, canSeeCost: false, ...o });
  test("a grant is required, using perm when the page rides another grant", () => {
    const seen = [];
    const v = makeVisible({ user: { role: "user" }, canAccess: (p) => { seen.push(p); return p === "quotes"; }, canSeeCost: false });
    expect(v(item({ id: "catalogues", perm: "quotes" }))).toBe(true);
    expect(v(item({ id: "leads" }))).toBe(false);
    expect(seen).toEqual(["quotes", "leads"]);
  });
  test("admin-only pages need an administrator; landing-price pages need cost access", () => {
    expect(rule({})(item({ adminOnly: true }))).toBe(false);
    expect(rule({ user: { role: "admin" } })(item({ adminOnly: true }))).toBe(true);
    expect(rule({})(item({ costOnly: true }))).toBe(false);
    expect(rule({ canSeeCost: true })(item({ costOnly: true }))).toBe(true);
  });
  test("switched-off modules stay hidden whatever the grant (reports are off by default)", () => {
    expect(rule({ user: { role: "admin" } })(item({ id: "reports" }))).toBe(false);
    expect(rule({ user: { role: "admin" } })(item({ id: "leads" }))).toBe(true);
  });
  test("a missing canAccess answer is a no", () => {
    expect(rule({ canAccess: () => undefined })(item({}))).toBe(false);
  });
});

describe("the sidebar puts the daily work first", () => {
  const order = () => buildSections(all).flatMap((s) => s.items.map((i) => i.id));
  const at = (id) => order().indexOf(id);
  test("My Day opens the menu: Home, approvals, and the daily planner (order of use, Dec 2026)", () => {
    // Tasks, Meet Planner, Lead Follow-ups and Work Scheduler are reached from Daily Planner's own tab
    // strip (PlannerTabs), not their own My Day row — see HIDDEN_FROM_SIDEBAR.
    expect(order().slice(0, 3)).toEqual(["dashboard", "approvals", "daily-planner"]);
  });
  test("selling comes before orders, orders before the accounts desk", () => {
    ["leads", "store-walk", "quotes"].forEach((id) => expect(at(id)).toBeLessThan(at("sales")));
    expect(at("sales")).toBeLessThan(at("delivery-challans"));
    expect(at("delivery-challans")).toBeLessThan(at("outstanding"));
    expect(at("outstanding")).toBeLessThan(at("invoice-gen"));
  });
  test("daily work is nearer the top than catalogues, reports and administration; stock follows selling", () => {
    // Live traffic Dec 11-18 2026: Stock is opened more than the accounts desk, so it sits right after Sales.
    ["quotes", "store-walk", "visitors", "leads"].forEach((id) => expect(at(id)).toBeLessThan(at("inventory")));
    expect(at("inventory")).toBeLessThan(at("sales"));
    ["leads", "quotes", "outstanding", "invoice-gen", "expenses"].forEach((id) => {
      ["catalogues", "analytics", "roles", "forms", "data-centre", "go-live", "audit-trail"].forEach((later) =>
        expect(at(id)).toBeLessThan(at(later)));
    });
    expect(buildSections(all).slice(-2).map((s) => s.id)).toEqual(["people", "setup"]);
  });
  test("purchase orders have one primary place (Stock), manufacturer orders another (Orders & Delivery)", () => {
    const where = (id) => buildSections(all).find((s) => s.items.some((i) => i.id === id)).id;
    expect(where("purchase-orders")).toBe("stock");
    expect(where("manufacturer-orders")).toBe("orders");
  });
  test("an accounts login sees My Day then Accounts, with no selling headings", () => {
    const acct = new Set(["dashboard", "tasks", "invoice-gen", "finance-payments", "outstanding", "expenses", "cashbook"]);
    const sections = buildSections((i) => acct.has(i.id));
    expect(sections.map((s) => s.id)).toEqual(["today", "accounts"]);
  });
});

describe("the phone and tablet tab bar", () => {
  const can = (ids) => (i) => [].concat(i.perm || i.id).some((p) => ids.includes(p));
  test("a sales login gets Home, Leads, Store walk and Quotes", () => {
    const items = quickItems(can(["dashboard", "leads", "quotes", "tasks", "customers"]));
    expect(items.map((i) => i.short)).toEqual(["Home", "Leads", "Store walk", "Quotes"]);
  });
  test("an accounts login gets Home, Outstanding, Invoices and Payments", () => {
    const items = quickItems(can(["dashboard", "outstanding", "invoice-gen", "finance-payments", "expenses", "tasks"]));
    expect(items.map((i) => i.short)).toEqual(["Home", "Outstanding", "Invoices", "Payments"]);
  });
  test("a stock login gets Stock, Goods in and Transfers; a delivery login Orders, Challans and Service", () => {
    expect(quickItems(can(["dashboard", "inventory"])).map((i) => i.short)).toEqual(["Home", "Stock", "Goods in", "Transfers"]);
    expect(quickItems(can(["dashboard", "sales", "projects"])).map((i) => i.short)).toEqual(["Home", "Orders", "Challans", "Service"]);
  });
  test("an admin gets Home, Approvals, Quotes and Outstanding", () => {
    expect(quickItems(all, 4, undefined, { isAdmin: true }).map((i) => i.short)).toEqual(["Home", "Approvals", "Quotes", "Outstanding"]);
  });
  test("tabs picked on the Role win, keep their order, and still skip pages the person can't open", () => {
    const roleTabs = ["quotes", "inventory", "quotes", "payroll", "leads"];
    expect(quickItems(can(["quotes", "inventory", "leads"]), 4, undefined, { roleTabs }).map((i) => i.id)).toEqual(["quotes", "inventory", "leads"]);
    expect(quickItems(can(["dashboard", "leads", "quotes"]), 4, undefined, { roleTabs: ["payroll"] }).map((i) => i.short))
      .toEqual(["Home", "Leads", "Store walk", "Quotes"]);                  // nothing they can open: the usual set
  });
  test("short of a full set, the rest are topped up from the common pages", () => {
    expect(quickItems(can(["dashboard", "leads", "outstanding"])).map((i) => i.id)).toEqual(["dashboard", "leads", "outstanding"]);
  });
  test("pages the person can't open never appear, and there are at most four", () => {
    expect(quickItems(() => false)).toEqual([]);
    expect(quickItems(all)).toHaveLength(4);
  });
});
