// Dashboard isn't granted to every Role (it carries company-wide numbers a
// scoped rep shouldn't see), so the two routes that land there after login
// ("/" and "/overview", both page="dashboard" landing) must send a blocked
// person to the first page they can actually open instead of showing a bare
// "No access" screen the moment they sign in. Every other protected route
// is unchanged: blocked there still means "No access".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ProtectedRoute from "./ProtectedRoute";

let mockUser = { role: "user", role_id: "r1" };
let mockAccess = () => false;
let navigateTo = null;
let mockState;
jest.mock("react-router-dom", () => ({
  Navigate: ({ to }) => { navigateTo = to; return <div data-testid="navigate" data-to={to} />; },
  useLocation: () => ({ pathname: "/", state: mockState }),
}));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: mockUser, loading: false, canAccess: (p) => mockAccess(p) }) }));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const mount = async (props) => {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<ProtectedRoute {...props}><div data-testid="page">content</div></ProtectedRoute>); });
};
afterEach(() => {
  if (root) { act(() => root.unmount()); host.remove(); root = undefined; }
  mockUser = { role: "user", role_id: "r1" };
  mockAccess = () => false;
  navigateTo = null;
});

test("a landing route sends a Dashboard-less person to the first page they can open", async () => {
  mockAccess = (p) => (Array.isArray(p) ? p : [p]).includes("quotes"); // no dashboard, no leads, but quotes yes
  await mount({ page: "dashboard", landing: true });
  expect(navigateTo).toBe("/sales-dashboard");   // their own sales figures come first (docs/SALES_DASHBOARD.md)
});

test("a non-landing route still shows No access, never a redirect", async () => {
  mockAccess = (p) => (Array.isArray(p) ? p : [p]).includes("quotes");
  await mount({ page: "payroll" });
  expect(navigateTo).toBeNull();
  expect(host.textContent).toContain("No access");
});

test("a Role-less account keeps the No Role message, not a redirect loop", async () => {
  mockUser = { role: "user", needs_role: true };
  mockAccess = () => false;
  await mount({ page: "dashboard", landing: true });
  expect(navigateTo).toBeNull();
  expect(host.textContent).toContain("No Role assigned");
});

test("someone with nothing but Dashboard-adjacent grants still sees No access rather than a loop to nowhere", async () => {
  mockAccess = () => false; // nothing granted at all
  await mount({ page: "dashboard", landing: true });
  expect(navigateTo).toBeNull();
  expect(host.textContent).toContain("No access");
});

test("a person who can see Dashboard renders it, landing or not", async () => {
  mockAccess = () => true;
  await mount({ page: "dashboard", landing: true });
  expect(navigateTo).toBeNull();
  expect(host.querySelector('[data-testid="page"]')).not.toBeNull();
});

test("an explicit launch page (Role Manager) wins even when Dashboard is also open", async () => {
  mockUser = { role: "user", role_id: "r1", landing_page: "leads" };
  mockAccess = () => true; // can see Dashboard too, but the chosen page still takes it
  await mount({ page: "dashboard", landing: true });
  expect(navigateTo).toBe("/leads");
});

test("an explicit launch page no longer open to them is dropped, not a dead end", async () => {
  mockUser = { role: "user", role_id: "r1", landing_page: "payroll" }; // their Role lost Payroll
  mockAccess = (p) => (Array.isArray(p) ? p : [p]).includes("quotes"); // dashboard still blocked too
  await mount({ page: "dashboard", landing: true });
  expect(navigateTo).toBe("/sales-dashboard"); // falls back to firstAccessiblePath, same as having no launch page set
});

test("a page opened from a tab (state.picked) is not sent on to the launch page", async () => {
  mockUser = { role: "user", role_id: "r1", landing_page: "leads" };
  mockAccess = () => true;
  mockState = { picked: true };
  await mount({ page: "dashboard", landing: true });
  mockState = undefined;
  expect(navigateTo).toBeNull();
});
