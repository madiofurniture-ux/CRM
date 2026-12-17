import { splitTabs } from "@/lib/apps";

const items = ["a", "b", "c", "d", "e"].map((id) => ({ id, label: id }));
const widths = { a: 100, b: 100, c: 100, d: 100, e: 100, __more: 80 };

test("shows every tab when they fit", () => {
  // 5 × 100px, the active one set in bold (+8%).
  expect(splitTabs(items, widths, 510, "a").extra).toEqual([]);
  expect(splitTabs(items, widths, 500, "a").extra).not.toEqual([]);
});

test("fills the row before reaching for More", () => {
  const { shown, extra } = splitTabs(items, widths, 400, "a");
  // 400 − 80 for More leaves room for three 100px tabs (the active one is a little wider).
  expect(shown.map((i) => i.id)).toEqual(["a", "b", "c"]);
  expect(extra.map((i) => i.id)).toEqual(["d", "e"]);
});

test("the page you're on keeps its tab in the bar", () => {
  const { shown, extra } = splitTabs(items, widths, 400, "e");
  expect(shown.map((i) => i.id)).toEqual(["a", "b", "e"]);
  expect(extra.map((i) => i.id)).toEqual(["c", "d"]);
});

test("shows everything until widths are measured", () => {
  expect(splitTabs(items, null, 0, "a").shown).toHaveLength(5);
});

// ── One job, one tab: the pages on a strip have no tab of their own (TAB_GROUPS) ──
const {
  APPS, PLANNER_FOLDED, TAB_GROUPS, PAGE_MOUNTED_GROUPS, activeTabId, appForPage, tabsFor, groupOf, pagesFor,
  launcherSections, matchPages,
} = require("@/lib/apps");
const { NAV } = require("@/lib/nav");
const app = (id) => APPS.find((a) => a.id === id);
const everything = () => true;
const tabItems = (a, visible = everything) => tabsFor(a, visible).map((id) => ({ id }));

test("no app shows a strip's pages as tabs beside the tab that stands for them", () => {
  APPS.forEach((a) => {
    const ids = tabsFor(a, everything);
    Object.entries(TAB_GROUPS).forEach(([lead, pages]) => {
      if (ids.includes(lead)) pages.forEach((p) => expect(ids).not.toContain(p));
    });
  });
  expect(tabsFor(app("people"), everything)).toEqual(["daily-planner", "approvals", "attendance", "discussions", "promoter-meetings"]);
});

test("the menu is seven short rows of tabs, about half what it was", () => {
  expect(APPS.map((a) => a.label)).toEqual(["Sales", "Delivery", "Stock & Buying", "Money", "Team", "Insights", "Setup"]);
  expect(tabsFor(app("sales"), everything)).toEqual(["dashboard", "visitors", "leads", "quotes", "store-walk", "sales",
    "contacts", "catalogues", "daily-planner"]);
  APPS.forEach((a) => expect(a.tabs.length).toBeLessThanOrEqual(9));
  const total = APPS.reduce((n, a) => n + a.tabs.length, 0);
  expect(total).toBeLessThanOrEqual(42);
});

test("a page sits on one strip only, and every strip page is a real page", () => {
  const ids = new Set(NAV.map((n) => n.id));
  const seen = new Set();
  Object.entries(TAB_GROUPS).forEach(([lead, pages]) => {
    expect(ids.has(lead)).toBe(true);
    pages.forEach((p) => {
      expect(ids.has(p)).toBe(true);
      expect(seen.has(p)).toBe(false);
      seen.add(p);
    });
  });
  PAGE_MOUNTED_GROUPS.forEach((g) => expect(TAB_GROUPS[g]).toBeDefined());
});

test("every page is reached from the menu: a tab, or a strip under a tab", () => {
  const reached = new Set(APPS.flatMap((a) => pagesFor(a, everything)));
  NAV.forEach((n) => expect([n.id, reached.has(n.id)]).toEqual([n.id, true]));
});

test("groupOf names the strip a page is on", () => {
  expect(groupOf("stock-ledger")).toBe("stock-transfers");
  expect(groupOf("stock-transfers")).toBe("stock-transfers");
  expect(groupOf("finance-payments")).toBe("invoice-gen");
  expect(groupOf("whatsapp-campaigns")).toBe("leads");
  expect(groupOf("visitors")).toBeNull();
});

test("the launcher lists each page once, under the first app that has it, strip pages included", () => {
  const secs = launcherSections(APPS, everything);
  const all = secs.flatMap((s) => s.ids);
  expect(new Set(all).size).toBe(all.length);
  expect(secs.find((s) => s.app.id === "sales").ids).toEqual(expect.arrayContaining(["followups", "calls", "whatsapp", "pipeline"]));
  expect(secs.find((s) => s.app.id === "service").ids).not.toContain("sales");        // already under Sales
  // A person without stock pages gets no Stock & Buying section.
  const salesOnly = (id) => ["dashboard", "leads", "quotes"].includes(id);
  expect(launcherSections(APPS, salesOnly).map((s) => s.app.id)).toEqual(["sales"]);
});

test("page search finds pages by name and by the words people use", () => {
  const items = NAV.map((n) => ({ id: n.id, label: n.label, to: n.to }));
  expect(matchPages(items, "eway").map((i) => i.id)).toEqual(expect.arrayContaining(["eway-bills", "delivery-challans"]));
  expect(matchPages(items, "grn")[0].id).toBe("goods-receipts");
  expect(matchPages(items, "wallet")[0].id).toBe("cashbook");
  expect(matchPages(items, "stock")[0].id).toBe("inventory");
  expect(matchPages(items, "x")).toEqual([]);
});

test("every page that lost its tab is still reached from a strip", () => {
  const before = ["start-here", "dashboard", "leads", "followups", "store-walk", "quotes", "quote-followups", "tasks", "meetplan",
    "customers", "sales", "visitors", "calls", "pipeline", "deals", "architects", "catalogues", "virtual-catalogue", "architect-studio",
    "vendor-brochures", "quote-builder", "contacts", "whatsapp", "whatsapp-campaigns"];
  const sales = tabItems(app("sales"));
  before.forEach((page) => expect([page, activeTabId(page, sales)]).not.toEqual([page, null]));
  const stock = tabItems(app("stock"));
  ["product-sets", "map-materials", "inv-analytics", "manufacturer-orders", "procurement", "stock-counts", "stock-ledger"]
    .forEach((page) => expect([page, activeTabId(page, stock)]).not.toEqual([page, null]));
  const money = tabItems(app("finance"));
  expect(activeTabId("finance-payments", money)).toBe("invoice-gen");
  expect(activeTabId("expenses", money)).toBe("cashbook");
  expect(activeTabId("tally", money)).toBe("cashbook");
  expect(activeTabId("incentives", money)).toBe("pnl");
});

test("someone who can't open a group's first page gets its other pages as tabs instead", () => {
  const noPlanner = (id) => id !== "daily-planner";
  expect(tabsFor(app("people"), noPlanner)).toEqual(["tasks", "meetplan", "work-schedule", "approvals", "attendance", "discussions", "promoter-meetings"]);
  expect(tabsFor(app("people"), (id) => id === "tasks" || id === "attendance")).toEqual(["tasks", "attendance"]);
  // No Catalogues grant, but the Virtual Catalogue opens with the leads grant and the Sample Library with Stock: they keep a tab.
  const noCatalogues = (id) => id !== "catalogues" && id !== "vendor-brochures";
  expect(tabsFor(app("sales"), noCatalogues)).toEqual(["dashboard", "visitors", "leads", "quotes", "store-walk", "sales",
    "contacts", "virtual-catalogue", "architect-studio", "samples", "daily-planner"]);
  // No wallets grant, but money requests open for everyone who raises them.
  expect(tabsFor(app("finance"), (id) => id === "expenses")).toEqual(["expenses"]);
});

test("a tab is lit on the pages reached from its strip", () => {
  const people = tabItems(app("people"));
  PLANNER_FOLDED.forEach((page) => expect(activeTabId(page, people)).toBe("daily-planner"));
  expect(activeTabId("attendance", people)).toBe("attendance");
  expect(activeTabId("payroll", people)).toBe("attendance");
  expect(activeTabId("leads", people)).toBeNull();
  expect(activeTabId("followups", people)).toBeNull();                        // Lead Follow-ups is Leads' now, not the planner's
  const sales = tabItems(app("sales"));
  expect(activeTabId("followups", sales)).toBe("leads");
  expect(activeTabId("calls", sales)).toBe("leads");
  expect(activeTabId("pipeline", sales)).toBe("quotes");
  expect(activeTabId("deals", sales)).toBe("quotes");
  expect(activeTabId("quote-builder", sales)).toBe("quotes");
  expect(activeTabId("store-walk", sales)).toBe("store-walk");
  expect(activeTabId("architects", sales)).toBe("contacts");                  // Contacts leads the people pages
  expect(activeTabId("customers", sales)).toBe("contacts");
  expect(activeTabId("vendor-brochures", sales)).toBe("catalogues");
  expect(activeTabId("tasks", sales)).toBe("daily-planner");
  expect(activeTabId("start-here", sales)).toBe("dashboard");
  // Without Daily Planner the page's own tab is the one lit.
  expect(activeTabId("tasks", tabItems(app("people"), (id) => id !== "daily-planner"))).toBe("tasks");
});

test("the app follows the page, and Daily Planner's home is Team", () => {
  const apps = APPS.map((a) => ({ id: a.id, items: tabItems(a) }));
  // Nothing chosen yet: Daily Planner and the pages on its strip open in Team, not in Sales.
  ["daily-planner", "tasks", "meetplan", "work-schedule"].forEach((page) => expect(appForPage(apps, "", page).id).toBe("people"));
  ["followups", "calls", "pipeline", "architects", "virtual-catalogue", "customers", "contacts"].forEach((page) => expect(appForPage(apps, "", page).id).toBe("sales"));
  // The app the person chose stays while it covers the page.
  expect(appForPage(apps, "sales", "tasks").id).toBe("sales");
  expect(appForPage(apps, "service", "sales").id).toBe("service");           // Orders sit in Sales and Delivery
  expect(appForPage(apps, "service", "feedback").id).toBe("service");
  expect(appForPage(apps, "people", "followups").id).toBe("sales");           // Team has no Leads tab: follow the page
  expect(appForPage(apps, "stock", "tasks").id).toBe("people");
  expect(appForPage(apps, "", "stock-ledger").id).toBe("stock");
  expect(appForPage(apps, "", "expenses").id).toBe("finance");
  expect(appForPage(apps, "stock", "nowhere").id).toBe("stock");              // a page no app lists keeps the chosen app
});

test("Petty Cash sits next to Wallets & Cashbooks, and buying shares one strip", () => {
  expect(TAB_GROUPS.cashbook[0]).toBe("petty");
  expect(TAB_GROUPS["purchase-orders"]).toEqual(["manufacturer-orders", "procurement"]);
  const ids = NAV.map((n) => n.id);
  expect(ids.indexOf("petty")).toBe(ids.indexOf("cashbook") + 1);
});
