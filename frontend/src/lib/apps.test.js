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

// ── Tasks, Meet Planner and Work Scheduler live on Daily Planner's strip, not in the app's tab row ──
const { APPS, PLANNER_FOLDED, activeTabId, tabsFor } = require("@/lib/apps");
const app = (id) => APPS.find((a) => a.id === id);
const everything = () => true;

test("no app shows the planner's pages as tabs beside Daily Planner", () => {
  APPS.forEach((a) => {
    const ids = tabsFor(a, everything);
    PLANNER_FOLDED.forEach((f) => expect(ids).not.toContain(f));
  });
  expect(tabsFor(app("people"), everything)).toEqual(["daily-planner", "approvals", "attendance", "payroll", "discussions"]);
  expect(tabsFor(app("sales"), everything)).toContain("daily-planner");
  expect(tabsFor(app("sales"), everything)).toContain("followups");          // Lead Follow-ups keeps its Sales tab
});

test("someone who can't open Daily Planner gets the pages as tabs instead", () => {
  const noPlanner = (id) => id !== "daily-planner";
  expect(tabsFor(app("people"), noPlanner)).toEqual(["tasks", "meetplan", "work-schedule", "approvals", "attendance", "payroll", "discussions"]);
  const onlyTasks = (id) => id === "tasks" || id === "attendance";
  expect(tabsFor(app("people"), onlyTasks)).toEqual(["tasks", "attendance"]);
});

test("Daily Planner's tab is lit on the pages reached from its strip", () => {
  const people = tabsFor(app("people"), everything).map((id) => ({ id }));
  ["tasks", "meetplan", "work-schedule", "followups"].forEach((page) => expect(activeTabId(page, people)).toBe("daily-planner"));
  expect(activeTabId("attendance", people)).toBe("attendance");
  expect(activeTabId("leads", people)).toBeNull();
  const sales = tabsFor(app("sales"), everything).map((id) => ({ id }));
  expect(activeTabId("followups", sales)).toBe("followups");                  // its own tab wins where it has one
  expect(activeTabId("tasks", sales)).toBe("daily-planner");
  // Without Daily Planner the page's own tab is the one lit.
  const fallback = tabsFor(app("people"), (id) => id !== "daily-planner").map((id) => ({ id }));
  expect(activeTabId("tasks", fallback)).toBe("tasks");
});

test("the app follows the page, and Daily Planner's home is People", () => {
  const { appForPage } = require("@/lib/apps");
  const apps = APPS.map((a) => ({ id: a.id, items: tabsFor(a, everything).map((id) => ({ id })) }));
  // Nothing chosen yet: Daily Planner and the pages on its strip open in People, as before, not in Sales.
  ["daily-planner", "tasks", "meetplan", "work-schedule"].forEach((page) => expect(appForPage(apps, "", page).id).toBe("people"));
  expect(appForPage(apps, "", "followups").id).toBe("sales");                 // its own Sales tab comes first
  expect(appForPage(apps, "", "customers").id).toBe("sales");                 // other shared pages: first app, unchanged
  // The app the person chose stays while it covers the page.
  expect(appForPage(apps, "sales", "tasks").id).toBe("sales");
  expect(appForPage(apps, "service", "daily-planner").id).toBe("service");
  expect(appForPage(apps, "stock", "tasks").id).toBe("people");               // Stock has no planner tab: follow the page
  expect(appForPage(apps, "stock", "nowhere").id).toBe("stock");              // a page no app lists keeps the chosen app
});
