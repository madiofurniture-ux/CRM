import { NAV } from "@/lib/nav";
import { LAYOUT, PATHS, SCREENS, TASKS, TOURS, guideRole, pathById, screenGuide, taskAvailable, taskById } from "@/lib/guides";

const navIds = new Set(NAV.map((n) => n.id));

test("every task needs a real page grant, opens a real menu route and names a walkthrough that exists", () => {
  const routes = new Set(NAV.map((n) => n.to));
  TASKS.forEach((t) => {
    expect({ id: t.id, perm: navIds.has(t.perm) }).toEqual({ id: t.id, perm: true });
    expect({ id: t.id, to: routes.has(t.to) }).toEqual({ id: t.id, to: true });
    if (t.tour) expect({ id: t.id, tour: !!TOURS[t.tour] }).toEqual({ id: t.id, tour: true });
    expect(t.steps.length).toBeGreaterThan(1);
  });
  expect(new Set(TASKS.map((t) => t.id)).size).toBe(TASKS.length);
});

test("walkthroughs start on a screen and point at something", () => {
  Object.entries(TOURS).forEach(([name, steps]) => {
    expect({ name, first: !!steps[0].to }).toEqual({ name, first: true });
    steps.forEach((s) => expect(s.target && s.text).toBeTruthy());
    expect(taskById(name)).toBeTruthy();                     // finishing a walkthrough ticks its task
  });
});

test("the Help panel finds the right screen", () => {
  expect(screenGuide("/").title).toBe("Dashboard");
  expect(screenGuide("/quotes/walk").title).toBe("Store Walk Quote");
  expect(screenGuide("/quotes/ws/123").title).toBe("Quotation");
  expect(screenGuide("/quotes").tour).toBe("quote");
  expect(screenGuide("/visitors").steps[1]).toMatch(/Log Visitor/);
  expect(screenGuide("/admin/go-live")).toBeNull();
  expect(screenGuide("/items-to-approve").title).toBe("Items to Approve");
  expect(screenGuide("/admin/flows").title).toBe("Flows");
  SCREENS.forEach((s) => { if (s.task) expect(taskById(s.task)).toBeTruthy(); });
});

test("every path names real tasks, once each, with stages and habits", () => {
  expect(PATHS.map((p) => p.id)).toEqual(["sales", "manager", "accounts", "reception", "store", "admin", "staff"]);
  PATHS.forEach((p) => {
    const ids = p.stages.flatMap((st) => st.tasks);
    ids.forEach((id) => expect({ path: p.id, id, real: !!taskById(id) }).toEqual({ path: p.id, id, real: true }));
    expect({ path: p.id, unique: new Set(ids).size }).toEqual({ path: p.id, unique: ids.length });
    expect(p.stages.length).toBeGreaterThan(0);
    expect(p.habits.length).toBeGreaterThan(1);
    expect(p.intro).toBeTruthy();
  });
  expect(pathById("nope").id).toBe("staff");
  expect(LAYOUT.length).toBeGreaterThan(3);
});

const can = (grants = {}, approves = []) => ({
  access: (ids) => [].concat(ids).some((i) => grants[i]),
  act: (m, a) => a === "approve" && approves.includes(m),
});

test("the path is chosen from what the person can open", () => {
  expect(guideRole(null, can())).toBe("staff");
  expect(guideRole({ role: "admin" }, can())).toBe("admin");
  expect(guideRole({ role: "accountant" }, can({ leads: true }))).toBe("accounts");
  expect(guideRole({ role: "user" }, can({ "invoice-gen": true, cashbook: true }))).toBe("accounts");
  expect(guideRole({ role: "user" }, can({ expenses: true, "finance-payments": true, visitors: true }))).toBe("reception");   // pages open to all don't make someone "accounts"
  expect(guideRole({ role: "user" }, can({ leads: true, quotes: true }))).toBe("sales");
  expect(guideRole({ role: "user" }, can({ leads: true, quotes: true }, ["quotes"]))).toBe("manager");
  expect(guideRole({ role: "user" }, can({ leads: true, "invoice-gen": true }))).toBe("sales");   // sells and does money: sales first
  expect(guideRole({ role: "user" }, can({ visitors: true, calls: true }))).toBe("reception");
  expect(guideRole({ role: "user" }, can({ inventory: true }))).toBe("store");
  expect(guideRole({ role: "user" }, can({ attendance: true }))).toBe("staff");
});

test("setup tasks are for administrators and money tasks need the money Role", () => {
  const all = () => true;
  expect(taskAvailable(taskById("roles"), { role: "admin" }, all)).toBe(true);
  expect(taskAvailable(taskById("roles"), { role: "user" }, all)).toBe(false);
  expect(taskAvailable(taskById("flow"), { role: "user" }, all)).toBe(false);
  const noMoney = (ids) => ![].concat(ids).includes("invoice-gen") && ![].concat(ids).includes("finance-payments") ? true : [].concat(ids).includes("finance-payments");
  expect(taskAvailable(taskById("payment"), { role: "user" }, noMoney)).toBe(false);
  expect(taskAvailable(taskById("payment"), { role: "user" }, all)).toBe(true);
  expect(taskAvailable(null, { role: "admin" }, all)).toBe(false);
});

test("the guide teaches the walk-in to lead to order chain", () => {
  expect(taskById("walkin").steps.join(" ")).toMatch(/Save & make lead/);
  expect(taskById("walkin-lead").steps.join(" ")).toMatch(/Make lead/);
  expect(taskById("convert").steps.join(" ")).toMatch(/Convert to sale/);
  expect(screenGuide("/visitors").tips.join(" ")).toMatch(/Lead & quotations/);
  expect(screenGuide("/contacts").title).toBe("Contacts");
  expect(screenGuide("/architects/abc").title).toBe("Architects");
  expect(screenGuide("/architect-studio")?.title).not.toBe("Architects");
  expect(pathById("sales").stages.flatMap((s) => s.tasks)).toEqual(expect.arrayContaining(["walkin-lead", "convert"]));
});

test("Turn a walk-in into a lead needs leads create, not just view", () => {
  const t = taskById("walkin-lead");
  const access = () => true;
  expect(taskAvailable(t, { role: "user" }, access, (m, a) => !(m === "leads" && a === "create"))).toBe(false);
  expect(taskAvailable(t, { role: "user" }, access, () => true)).toBe(true);
});
