import React, { act } from "react";
import { createRoot } from "react-dom/client";
import HomeDashboards from "./HomeDashboards";

jest.mock("@/pages/SalesDashboards", () => ({ __esModule: true, default: ({ tabs }) => <div data-testid="charts">{tabs}</div> }));
jest.mock("@/pages/SalesDashboard", () => ({ __esModule: true, default: ({ tabs }) => <div data-testid="figures">{tabs}</div> }));
jest.mock("@/components/home/DashboardTabs", () => ({ __esModule: true,
  default: ({ onPick }) => <button data-testid="pick-figures" onClick={() => onPick("figures")}>figures</button> }));
jest.mock("@/pages/BusinessPulse", () => ({ __esModule: true, default: ({ tabs }) => <div data-testid="pulse">{tabs}</div> }));
let mockAuth = null;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => mockAuth }));
jest.mock("@/components/home/HomeOverview", () => ({ __esModule: true, default: () => <div data-testid="today" /> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
beforeEach(() => { mockAuth = null; try { window.localStorage.clear(); } catch { /* */ } });
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; });
const mount = () => { const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h); act(() => root.render(<HomeDashboards />)); };
const $ = (s) => document.querySelector(s);

test("Home opens on the donut Dashboards, switches to Sales figures and remembers it", () => {
  mount();
  expect($("[data-testid=charts]")).not.toBeNull();
  expect($("[data-testid=today]")).not.toBeNull();
  act(() => $("[data-testid=pick-figures]").click());
  expect($("[data-testid=figures]")).not.toBeNull();
  act(() => root.unmount()); root = undefined; document.body.innerHTML = "";
  mount();
  expect($("[data-testid=figures]")).not.toBeNull();
});

test("Sales & collections opens on Home only for someone who can see analytics", () => {
  window.localStorage.setItem("madio.filter.home.dashboard", JSON.stringify("pulse"));
  mockAuth = { canAccess: (p) => p === "analytics" };
  mount();
  expect($("[data-testid=pulse]")).not.toBeNull();
  act(() => root.unmount()); root = undefined; document.body.innerHTML = "";
  mockAuth = { canAccess: () => false };
  mount();
  expect($("[data-testid=pulse]")).toBeNull();
});
