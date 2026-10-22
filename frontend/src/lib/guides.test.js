import { NAV } from "@/lib/nav";
import { SCREENS, TASKS, TOURS, screenGuide, taskById } from "@/lib/guides";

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
  expect(screenGuide("/admin/roles")).toBeNull();
  SCREENS.forEach((s) => { if (s.task) expect(taskById(s.task)).toBeTruthy(); });
});
