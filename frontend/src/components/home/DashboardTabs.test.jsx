import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DashboardTabs from "./DashboardTabs";

let mockPath = "/";
let mockCan = () => true;
jest.mock("react-router-dom", () => ({
  NavLink: ({ to, children, className, ...p }) => <a href={to} className={typeof className === "function" ? className({ isActive: false }) : className} {...p}>{children}</a>,
  useLocation: () => ({ pathname: mockPath }),
}), { virtual: true });
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canAccess: (p) => mockCan(p) }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; mockPath = "/"; mockCan = () => true; });
const mount = (el) => { const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h); act(() => root.render(el)); };
const $ = (s) => document.querySelector(s);

test("on Home the tabs switch in place and the lit one follows the pick", () => {
  const onPick = jest.fn();
  mount(<DashboardTabs homeView="charts" onPick={onPick} />);
  expect($("[data-testid=dashboard-tab-charts]").getAttribute("aria-pressed")).toBe("true");
  act(() => $("[data-testid=dashboard-tab-figures]").click());
  expect(onPick).toHaveBeenCalledWith("figures");
  expect($("[data-testid=dashboard-tab-overview]").getAttribute("href")).toBe("/overview");
});

test("elsewhere they are links, and Company overview needs the Dashboard grant", () => {
  mockPath = "/sales-dashboard";
  mockCan = (p) => p !== "dashboard";
  mount(<DashboardTabs />);
  expect($("[data-testid=dashboard-tab-charts]").getAttribute("href")).toBe("/dashboards");
  expect($("[data-testid=dashboard-tab-figures]").className).toContain("bg-white");
  expect($("[data-testid=dashboard-tab-overview]")).toBeNull();
});
