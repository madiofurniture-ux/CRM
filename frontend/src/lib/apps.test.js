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
const { APPS, PLANNER_FOLDED, TAB_GROUPS, activeTabId, appForPage, tabsFor } = require("@/lib/apps");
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
  expect(tabsFor(app("people"), everything)).toEqual(["daily-planner", "approvals", "attendance", "payroll", "discussions", "promoter-meetings"]);
});

test("Sales is ten tabs along the way a sale goes, with Store Walk on its own", () => {
  expect(tabsFor(app("sales"), everything)).toEqual(["dashboard", "visitors", "leads", "store-walk", "quotes", "sales",
    "contacts", "catalogues", "daily-planner", "start-here"]);
});

test("every page that lost its tab is still reached from a strip", () => {
  const before = ["start-here", "dashboard", "leads", "followups", "store-walk", "quotes", "quote-followups", "tasks", "meetplan",
    "customers", "sales", "visitors", "calls", "pipeline", "deals", "architects", "catalogues", "virtual-catalogue", "architect-studio",
    "vendor-brochures", "quote-builder", "contacts"];
  const sales = tabItems(app("sales"));
  before.forEach((page) => expect(activeTabId(page, sales)).not.toBeNull());
});

test("someone who can't open a group's first page gets its other pages as tabs instead", () => {
  const noPlanner = (id) => id !== "daily-planner";
  expect(tabsFor(app("people"), noPlanner)).toEqual(["tasks", "meetplan", "work-schedule", "approvals", "attendance", "payroll", "discussions", "promoter-meetings"]);
  expect(tabsFor(app("people"), (id) => id === "tasks" || id === "attendance")).toEqual(["tasks", "attendance"]);
  // No Catalogues grant, but the Virtual Catalogue opens with the leads grant and the Sample Library with Stock: they keep a tab.
  const noCatalogues = (id) => id !== "catalogues" && id !== "vendor-brochures";
  expect(tabsFor(app("sales"), noCatalogues)).toEqual(["dashboard", "visitors", "leads", "store-walk", "quotes", "sales",
    "contacts", "virtual-catalogue", "architect-studio", "samples", "daily-planner", "start-here"]);
});

test("a tab is lit on the pages reached from its strip", () => {
  const people = tabItems(app("people"));
  PLANNER_FOLDED.forEach((page) => expect(activeTabId(page, people)).toBe("daily-planner"));
  expect(activeTabId("attendance", people)).toBe("attendance");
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
  // Without Daily Planner the page's own tab is the one lit.
  expect(activeTabId("tasks", tabItems(app("people"), (id) => id !== "daily-planner"))).toBe("tasks");
});

test("the app follows the page, and Daily Planner's home is People", () => {
  const apps = APPS.map((a) => ({ id: a.id, items: tabItems(a) }));
  // Nothing chosen yet: Daily Planner and the pages on its strip open in People, not in Sales.
  ["daily-planner", "tasks", "meetplan", "work-schedule"].forEach((page) => expect(appForPage(apps, "", page).id).toBe("people"));
  ["followups", "calls", "pipeline", "architects", "virtual-catalogue", "customers", "contacts"].forEach((page) => expect(appForPage(apps, "", page).id).toBe("sales"));
  // The app the person chose stays while it covers the page.
  expect(appForPage(apps, "sales", "tasks").id).toBe("sales");
  expect(appForPage(apps, "service", "daily-planner").id).toBe("service");
  expect(appForPage(apps, "service", "architects").id).toBe("service");       // Delivery has Contacts (and its strip)
  expect(appForPage(apps, "people", "followups").id).toBe("sales");           // People has no Leads tab: follow the page
  expect(appForPage(apps, "stock", "tasks").id).toBe("people");
  expect(appForPage(apps, "stock", "nowhere").id).toBe("stock");              // a page no app lists keeps the chosen app
});
