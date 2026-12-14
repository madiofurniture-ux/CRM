import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ListCapBanner from "./ListCapBanner";
import { _resetListCaps, noteListAnswer } from "@/lib/listCap";

let mockPath = "/leads";
// react-router-dom v7 doesn't load under this Jest setup (same workaround as SectionTabs.test.jsx).
jest.mock("react-router-dom", () => ({ useLocation: () => ({ pathname: mockPath }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, host;
beforeEach(() => {
  mockPath = "/leads";
  window.history.pushState({}, "", "/leads");
  _resetListCaps();
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(() => { act(() => root.unmount()); host.remove(); });

test("shows nothing while no list on the screen was cut", () => {
  act(() => root.render(<ListCapBanner />));
  expect(host.querySelector("[data-testid='list-cap-banner']")).toBeNull();
});

test("says how many rows the cut list shows, and goes when a full answer comes", () => {
  act(() => root.render(<ListCapBanner />));
  act(() => noteListAnswer("/leads", { headers: { "x-list-truncated": "true", "x-list-limit": "3000" } }));
  const banner = host.querySelector("[data-testid='list-cap-banner']");
  expect(banner.textContent).toContain("Showing the first 3,000 leads in this list's order");
  expect(banner.getAttribute("role")).toBe("status");
  act(() => noteListAnswer("/leads", { headers: {} }));
  expect(host.querySelector("[data-testid='list-cap-banner']")).toBeNull();
});
