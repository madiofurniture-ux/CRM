import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ModernSidebar from "./ModernSidebar";

let mockPath = "/quotes";
let mockUser = { role: "user", name: "Test" };
let mockAccess = () => true;
let mockCreate = true;
jest.mock("react-router-dom", () => ({
  Link: ({ to, children, onClick, ...p }) => <a href={to} onClick={(e) => { e.preventDefault(); if (onClick) onClick(e); }} {...p}>{children}</a>,
  useLocation: () => ({ pathname: mockPath }),
  useNavigate: () => mockNavigate,
}));
const mockNavigate = jest.fn();
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: mockUser, canAccess: (p) => mockAccess(p), canDo: (m, a) => mockAccess(m) && (a !== "create" || mockCreate), canSeeCost: false }) }));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const mount = async (props = {}) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(<ModernSidebar {...props} />); }); };
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const links = () => [...host.querySelectorAll("a")].map((a) => a.getAttribute("data-testid"));
afterEach(() => { if (root) { act(() => root.unmount()); host.remove(); root = undefined; } window.localStorage.clear(); mockPath = "/quotes"; mockUser = { role: "user" }; mockAccess = () => true; mockCreate = true; });

test("lists only the pages the person has a grant for, grouped under their sections", async () => {
  mockAccess = (p) => ["quotes", "leads", "dashboard"].includes(Array.isArray(p) ? p[0] : p);
  await mount();
  expect(links()).toEqual(expect.arrayContaining(["modern-nav-dashboard", "modern-nav-leads", "modern-nav-quotes"]));
  expect(links()).not.toContain("modern-nav-inventory");
  expect(links()).not.toContain("modern-nav-roles");                       // admin-only
  const headings = [...host.querySelectorAll("button[aria-controls]")].map((b) => b.textContent);
  // Catalogue rides the quotes grant; Dashboards (Reports) rides the leads/quotes/visitors grant, so everyone who sells
  // reaches it; sections with nothing to show are not drawn.
  expect(headings).toEqual(["My Day", "Sales", "Catalogues & Studio", "Reports"]);
  expect(links()).toContain("modern-nav-sales-charts");
  expect(links()).not.toContain("modern-nav-reports");                     // the Reports page itself needs its own grant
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
  await click(heading("My Day"));
  expect(heading("My Day").getAttribute("aria-expanded")).toBe("false");
  expect(hidden("today")).toBe(true);
  expect(JSON.parse(window.localStorage.getItem("madio.nav.closed.v2"))).toEqual(expect.arrayContaining(["today"]));
  await click(heading("Sales"));                                            // the page you are on
  expect(hidden("sell")).toBe(false);
  act(() => root.unmount()); host.remove();
  await mount();                                                            // reloaded
  expect(hidden("today")).toBe(true);
});

test("weekly sections (reports, people, setup) start folded; daily ones start open", async () => {
  mockUser = { role: "admin" };
  await mount();
  const hidden = (id) => host.querySelector(`#nav-${id}`)?.hidden;
  expect(hidden("setup")).toBe(true);
  expect(hidden("people")).toBe(true);
  expect(hidden("today")).toBe(false);
  expect(hidden("accounts")).toBe(false);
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

test("Quick add lead is offered to someone who may create leads, goes to Leads' quick form, and is absent otherwise", async () => {
  await mount();
  const a = host.querySelector('[data-testid="modern-quick-add-lead"]');
  expect(a.getAttribute("href")).toBe("/leads?quick=1");
  expect(a.textContent).toContain("Quick add lead");
  act(() => root.unmount()); host.remove();
  mockCreate = false;
  await mount();
  expect(host.querySelector('[data-testid="modern-quick-add-lead"]')).toBeNull();
  act(() => root.unmount()); host.remove();
  mockCreate = true; mockAccess = (p) => p === "quotes";
  await mount();
  expect(host.querySelector('[data-testid="modern-quick-add-lead"]')).toBeNull();           // no Leads grant at all
});

test("collapsed, Quick add lead keeps its name", async () => {
  await mount({ collapsed: true });
  expect(host.querySelector('[data-testid="modern-quick-add-lead"]').getAttribute("aria-label")).toBe("Quick add lead");
});

test("a deep link marks both the page and its section", async () => {
  mockPath = "/quotes/ws/abc123";
  await mount();
  expect(host.querySelector('[aria-current="page"]').getAttribute("data-testid")).toBe("modern-nav-quotes");
  expect(host.querySelector("[data-current-section]").getAttribute("data-current-section")).toBe("sell");
  mockPath = "/customers/xyz";
  act(() => root.unmount()); host.remove();
  await mount();
  expect(host.querySelector('[aria-current="page"]').getAttribute("data-testid")).toBe("modern-nav-customers");
});

const type = async (input, value) => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(input, value); input.dispatchEvent(new Event("input", { bubbles: true })); });
};

test("Search menu finds a page by name or by a word people use for it, and hides the sections while typing", async () => {
  await mount();
  const input = host.querySelector('[data-testid="modern-menu-search-input"]');
  expect(input.getAttribute("placeholder")).toBe("Search menu");
  await type(input, "lea");
  expect(links()).toContain("modern-menu-search-hit-leads");
  expect(host.querySelector("#nav-sell").closest("div.flex-1").classList.contains("hidden")).toBe(true);
  await type(input, "grn");                                                 // a search word, not part of the name
  expect(links()).toContain("modern-menu-search-hit-goods-receipts");
  await type(input, "zzzz");
  expect(host.querySelector('[data-testid="modern-menu-search-empty"]')).not.toBeNull();
  await type(input, "");
  expect(host.querySelector("#nav-sell").closest("div.flex-1").classList.contains("hidden")).toBe(false);
});

test("Search menu only offers pages the person may open, and Enter opens the first hit", async () => {
  mockAccess = (p) => ["quotes", "leads", "dashboard"].includes(Array.isArray(p) ? p[0] : p);
  const onNavigate = jest.fn();
  mockNavigate.mockClear();
  await mount({ onNavigate });
  const input = host.querySelector('[data-testid="modern-menu-search-input"]');
  await type(input, "grn");
  expect(links()).not.toContain("modern-menu-search-hit-goods-receipts");
  await type(input, "leads");
  await act(async () => { input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); });
  expect(mockNavigate).toHaveBeenCalledWith("/leads");
  expect(onNavigate).toHaveBeenCalled();
});

test("collapsed, the menu search is a button that opens the page search box", async () => {
  const seen = jest.fn();
  window.addEventListener("madio:open-page-jumper", seen);
  await mount({ collapsed: true });
  expect(host.querySelector('[data-testid="modern-menu-search-input"]')).toBeNull();
  await click(host.querySelector('[data-testid="modern-menu-search-open"]'));
  expect(seen).toHaveBeenCalled();
  window.removeEventListener("madio:open-page-jumper", seen);
});

test("rarely used pages wait under More in their section; opening More is remembered", async () => {
  mockUser = { role: "admin" };
  await mount();
  expect(links()).toContain("modern-nav-leads");                            // everyday
  expect(links()).not.toContain("modern-nav-quote-followups");              // occasional
  const more = host.querySelector('[data-testid="modern-nav-more-sell"]');
  expect(more.textContent).toMatch(/^More \(\d+\)$/);
  await click(more);
  expect(links()).toContain("modern-nav-quote-followups");
  expect(more.textContent).toBe("Fewer");
  expect(JSON.parse(window.localStorage.getItem("madio.nav.more"))).toEqual(["sell"]);
  act(() => root.unmount()); host.remove();
  await mount();                                                            // reloaded
  expect(links()).toContain("modern-nav-quote-followups");
});

test("a page the person opens on 3 days in a month joins their everyday list", async () => {
  mockUser = { role: "admin" };
  const today = Math.floor(Date.now() / 86400000);
  window.localStorage.setItem("madio.nav.use", JSON.stringify({ "eway-bills": [today - 9, today - 4, today] }));
  await mount();
  expect(links()).toContain("modern-nav-eway-bills");
  expect(links()).not.toContain("modern-nav-pnl");
});

test("the page you are on is listed even when it is a rarely used one", async () => {
  mockUser = { role: "admin" };
  mockPath = "/quotes/builder";
  await mount();
  expect(links()).toContain("modern-nav-quote-builder");
  expect(links()).not.toContain("modern-nav-quote-followups");
});
