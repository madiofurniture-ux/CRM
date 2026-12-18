import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import MobileTabBar from "./MobileTabBar";
import { ASK_MADIO_OPEN } from "@/components/AskMadio";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", role: "staff", role_id: "r1" }, roles: [],
  canAccess: () => true, canOpen: () => true, canSeeCost: false }) }));
jest.mock("@/lib/apps", () => ({ navItemForPath: () => null }));
jest.mock("@/lib/navModel", () => ({ makeVisible: () => () => true,
  quickItems: () => ["dashboard", "leads", "store-walk", "quotes"].map((id) => ({ id, to: `/${id}`, short: id })) }));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const render = async (path = "/leads") => {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<MemoryRouter initialEntries={[path]}><MobileTabBar onMenu={() => {}} /></MemoryRouter>); });
};
afterEach(() => { act(() => root.unmount()); host.remove(); });

test("Ask MADIO sits in the middle of the four role tabs, before Menu", async () => {
  await render();
  const ids = [...host.querySelectorAll("[data-testid^='tab-']")].map((el) => el.dataset.testid);
  expect(ids).toEqual(["tab-dashboard", "tab-leads", "tab-ask-madio", "tab-store-walk", "tab-quotes", "tab-menu"]);
});

test("the Ask tab asks the one Ask MADIO panel to open", async () => {
  await render();
  const seen = jest.fn();
  window.addEventListener(ASK_MADIO_OPEN, seen);
  await act(async () => { host.querySelector("[data-testid='tab-ask-madio']").dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  window.removeEventListener(ASK_MADIO_OPEN, seen);
  expect(seen).toHaveBeenCalledTimes(1);
});

test("screens with their own bottom bar still hide the tab bar", async () => {
  await render("/quotes/builder");
  expect(host.querySelector("[data-testid='mobile-tabbar']")).toBeNull();
});
