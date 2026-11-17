import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PlannerTabs from "./PlannerTabs";

let mockPath = "/daily-planner";
// react-router-dom v7 doesn't load under this Jest setup (same workaround as GoingColdPanel.test.jsx):
// a plain anchor stands in for NavLink, with isActive driven off mockPath.
jest.mock("react-router-dom", () => ({
  NavLink: ({ to, children, className }) => {
    const cls = typeof className === "function" ? className({ isActive: to === mockPath }) : className;
    return <a href={to} className={cls}>{children}</a>;
  },
}));
let mockCanAccess = () => true;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canAccess: (p) => mockCanAccess(p) }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, host;
const mount = async () => {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<PlannerTabs />); });
};
afterEach(() => {
  if (root) act(() => root.unmount());
  host?.remove();
  root = undefined;
  mockCanAccess = () => true;
  mockPath = "/daily-planner";
});

test("shows the day-planning screens as tabs, with the current one highlighted", async () => {
  await mount();
  const tabs = [...host.querySelectorAll("a")];
  // Lead Follow-ups is on the Leads strip now (SectionTabs), not here.
  expect(tabs.map((a) => a.textContent)).toEqual(["Today", "Tasks", "Meetings", "Team"]);
  expect(tabs.find((a) => a.textContent === "Today").className).toContain("bg-white");
  expect(tabs.find((a) => a.textContent === "Tasks").className).not.toContain("bg-white");
});

test("a screen the person has no grant for is left out, same rule as the sidebar", async () => {
  mockCanAccess = (p) => p !== "meetplan"; // no Meet Planner grant
  await mount();
  expect([...host.querySelectorAll("a")].map((a) => a.textContent)).toEqual(["Today", "Tasks", "Team"]);
});

test("renders nothing when there is only one screen (or none) to switch between", async () => {
  mockCanAccess = (p) => p === "daily-planner";
  await mount();
  expect(host.querySelector('[data-testid="planner-tabs"]')).toBeNull();
  expect(host.querySelectorAll("a")).toHaveLength(0);
});
