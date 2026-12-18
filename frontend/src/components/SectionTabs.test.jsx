import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SectionTabs from "./SectionTabs";

let mockPath = "/leads";
// react-router-dom v7 doesn't load under this Jest setup (same workaround as PlannerTabs.test.jsx).
jest.mock("react-router-dom", () => ({
  NavLink: ({ to, children, className }) => {
    const cls = typeof className === "function" ? className({ isActive: to === mockPath }) : className;
    return <a href={to} className={cls}>{children}</a>;
  },
}));
let mockAuth = { user: { role: "sales" }, canAccess: () => true, canSeeCost: false };
jest.mock("@/context/AuthContext", () => ({ useAuth: () => mockAuth }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, host;
const mount = async (group) => {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<SectionTabs group={group} />); });
};
const labels = () => [...host.querySelectorAll("a")].map((a) => a.textContent);
afterEach(() => {
  if (root) act(() => root.unmount());
  host?.remove();
  root = undefined;
  mockPath = "/leads";
  mockAuth = { user: { role: "sales" }, canAccess: () => true, canSeeCost: false };
});

test("Leads ties its follow-ups, the call log and WhatsApp together, with the current screen highlighted", async () => {
  await mount("leads");
  expect(labels()).toEqual(["Leads", "Follow-ups", "Call Log", "WhatsApp", "Campaigns", "Email"]);
  const lit = [...host.querySelectorAll("a")].filter((a) => a.className.includes("bg-white"));
  expect(lit.map((a) => a.textContent)).toEqual(["Leads"]);
});

test("Quotes carries the two boards, the forecast, the follow-ups and the builder", async () => {
  mockPath = "/pipeline";
  await mount("quotes");
  expect(labels()).toEqual(["Quotes", "Deals board", "Forecast", "Quotation board", "Follow-ups", "Quote Builder"]);
  expect([...host.querySelectorAll("a")].find((a) => a.className.includes("bg-white")).textContent).toBe("Quotation board");
  act(() => root.unmount());
  host.remove();
  mockPath = "/deals";
  await mount("quotes");
  expect([...host.querySelectorAll("a")].find((a) => a.className.includes("bg-white")).textContent).toBe("Deals board");
});

test("vendor brochures show only to people who may see landing prices", async () => {
  await mount("catalogues");
  expect(labels()).toEqual(["Catalogues", "Virtual Catalogue", "Architect Studio", "Sample Library"]);
  act(() => root.unmount());
  host.remove();
  mockAuth = { ...mockAuth, canSeeCost: true };
  await mount("catalogues");
  expect(labels()).toEqual(["Catalogues", "Virtual Catalogue", "Architect Studio", "Vendor Brochures", "Sample Library"]);
});

test("a screen the person has no grant for is left out, and one screen alone draws no strip", async () => {
  mockAuth = { ...mockAuth, canAccess: (p) => !["calls", "whatsapp"].includes(p) };
  await mount("leads");
  expect(labels()).toEqual(["Leads", "Follow-ups", "Email"]);
  act(() => root.unmount());
  host.remove();
  mockAuth = { ...mockAuth, canAccess: (p) => p === "customers" };
  await mount("customers");
  expect(host.querySelector('[data-testid="section-tabs-customers"]')).toBeNull();
});

test("the shell draws the strip for groups no page mounts, kept clear of the page header", async () => {
  mockAuth = { user: { role: "admin" }, canAccess: () => true, canSeeCost: true };
  mockPath = "/stock-counts";
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<SectionTabs group="stock-transfers" placement="shell" />); });
  expect(labels()).toEqual(["Transfers", "Counts", "Ledger"]);
  expect(host.querySelector('[data-placement="shell"]')).not.toBeNull();
  expect([...host.querySelectorAll("a")].find((a) => a.className.includes("bg-white")).textContent).toBe("Counts");
});
