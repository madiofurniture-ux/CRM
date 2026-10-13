import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ModernSidebar from "./ModernSidebar";

let mockPath = "/quotes";
let mockUser = { role: "user", name: "Test" };
let mockAccess = () => true;
jest.mock("react-router-dom", () => ({
  Link: ({ to, children, onClick, ...p }) => <a href={to} onClick={(e) => { e.preventDefault(); if (onClick) onClick(e); }} {...p}>{children}</a>,
  useLocation: () => ({ pathname: mockPath }),
}));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: mockUser, canAccess: (p) => mockAccess(p), canSeeCost: false }) }));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const mount = async (props = {}) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(<ModernSidebar {...props} />); }); };
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const links = () => [...host.querySelectorAll("a")].map((a) => a.getAttribute("data-testid"));
afterEach(() => { if (root) { act(() => root.unmount()); host.remove(); root = undefined; } window.localStorage.clear(); mockPath = "/quotes"; mockUser = { role: "user" }; mockAccess = () => true; });

test("lists only the pages the person has a grant for, grouped under their sections", async () => {
  mockAccess = (p) => ["quotes", "leads", "dashboard"].includes(Array.isArray(p) ? p[0] : p);
  await mount();
  expect(links()).toEqual(expect.arrayContaining(["modern-nav-dashboard", "modern-nav-leads", "modern-nav-quotes"]));
  expect(links()).not.toContain("modern-nav-inventory");
  expect(links()).not.toContain("modern-nav-roles");                       // admin-only
  const headings = [...host.querySelectorAll("button[aria-expanded]")].map((b) => b.textContent);
  expect(headings).toEqual(["Home", "Sales", "Catalogue"]);                 // Catalogue rides the quotes grant; sections with nothing to show are not drawn
});

test("marks the page you are on, including a sub-route of it", async () => {
  mockPath = "/quotes/builder";
  await mount();
  const current = host.querySelector('[aria-current="page"]');
  expect(current.getAttribute("data-testid")).toBe("modern-nav-quote-builder");
  expect(host.querySelectorAll('[aria-current="page"]').length).toBe(1);
});

test("collapsed: icons only, but every link keeps its name for screen readers and as a tooltip", async () => {
  await mount({ collapsed: true });
  const leads = host.querySelector('[data-testid="modern-nav-leads"]');
  expect(leads.textContent).toBe("");
  expect(leads.getAttribute("aria-label")).toBe("Leads");
  expect(leads.getAttribute("title")).toBe("Leads");
  expect(host.querySelector("button[aria-expanded]")).toBeNull();           // no group headings in the icon rail
});

test("a group can be folded and the choice is remembered, but the group of the current page never folds", async () => {
  mockPath = "/leads";
  await mount();
  const heading = (name) => [...host.querySelectorAll("button[aria-expanded]")].find((b) => b.textContent === name);
  const hidden = (id) => host.querySelector(`#nav-${id}`).hidden;
  await click(heading("Home"));
  expect(heading("Home").getAttribute("aria-expanded")).toBe("false");
  expect(hidden("home")).toBe(true);
  expect(JSON.parse(window.localStorage.getItem("madio.nav.closed"))).toEqual(["home"]);
  await click(heading("Sales"));                                            // the page you are on
  expect(hidden("sales")).toBe(false);
  act(() => root.unmount()); host.remove();
  await mount();                                                            // reloaded
  expect(hidden("home")).toBe(true);
});

test("choosing a link tells the shell (so a phone drawer can close)", async () => {
  const onNavigate = jest.fn();
  await mount({ onNavigate });
  await click(host.querySelector('[data-testid="modern-nav-leads"]'));
  expect(onNavigate).toHaveBeenCalled();
});

test("a blocked localStorage does not break the sidebar", async () => {
  const spy = jest.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
  await mount();
  expect(links().length).toBeGreaterThan(5);
  spy.mockRestore();
});
