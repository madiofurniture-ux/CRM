// "leave" and "hr-attendance" are deliberately absent from server.py's ALL_MODULE_IDS — a company
// can never toggle them, api_hr.py's own admin/accountant/Role grant is the only gate. That means
// tenant.enabled_modules (server's effective_enabled_modules) can never list them either. canAccess's
// tenant.enabled_modules check must not apply to them, or a Role grant for "hr-attendance" (the kiosk
// grant, e.g. reception) would always be refused — exactly what happened before this fix: the
// Helpers tab in Attendance.jsx never rendered for a role_id account no matter what the Role granted.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { AuthProvider, useAuth } from "./AuthContext";
import { resetBootstrap } from "@/lib/bootstrap";

jest.mock("@/lib/theme", () => ({ applyTenantTheme: () => {} }));

let mockMeResponse;
let mockTenantResponse;
let mockRolesResponse;
let mockBootResponse;
const mockCalls = [];
jest.mock("@/lib/api", () => ({
  __esModule: true,
  default: {
    get: (path) => {
      mockCalls.push(path);
      if (path === "/bootstrap" && mockBootResponse) return Promise.resolve({ data: mockBootResponse });
      if (path === "/auth/me") return Promise.resolve({ data: mockMeResponse });
      if (path === "/tenants/me") return Promise.resolve({ data: mockTenantResponse });
      if (path === "/roles") return Promise.resolve({ data: mockRolesResponse });
      return Promise.reject(new Error(`unexpected GET ${path}`));
    },
  },
}));

let seen = {};
function Probe() {
  const { canAccess, canDo, rolesReady } = useAuth();
  if (!rolesReady) return null;
  seen = {
    hrAttendanceView: canAccess("hr-attendance"),
    hrAttendanceCreate: canDo("hr-attendance", "create"),
    leaveView: canAccess("leave"),
    payrollView: canAccess("payroll"), // still toggle-gated: IS in ALL_MODULE_IDS
    vendorOrdersEdit: canDo("vendor-orders", "edit"),
    documentsView: canAccess("documents"),        // Catalogues and brochure rebranding (App.js, nav.js)
    documentsCreate: canDo("documents", "create"),
  };
  return null;
}

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const mount = async () => {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<AuthProvider><Probe /></AuthProvider>); });
  // AuthProvider's /auth/me, /tenants/me and /roles fetches resolve across microtask ticks.
  await act(async () => { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); });
};

beforeEach(() => {
  localStorage.setItem("crm_token", "t1");
  seen = {};
  mockBootResponse = null;                 // an older server: the separate calls are used
  mockCalls.length = 0;
  resetBootstrap();
  // A fresh tenant: enabled_modules defaults to the server's ALL_MODULE_IDS snapshot, which never
  // included "leave" or "hr-attendance" (they were never meant to be company-toggleable).
  mockTenantResponse = { enabled_modules: ["dashboard", "payroll", "attendance"] };
  mockRolesResponse = [{ id: "role-kiosk", name: "Kiosk", permissions: [
    { module: "hr-attendance", view: true, create: true, edit: false, delete: false, approve: false, export: false },
  ] }];
});
afterEach(() => {
  act(() => root.unmount()); host.remove(); root = undefined;
  localStorage.clear();
});

test("a Role grant for hr-attendance is honored even though the tenant's module list never lists it", async () => {
  mockMeResponse = { id: "u1", role: "user", role_id: "role-kiosk", must_set_password: false };
  await mount();
  expect(seen.hrAttendanceView).toBe(true);
  expect(seen.hrAttendanceCreate).toBe(true);
});

test("leave (same exemption) is readable by a Role granting it, module-toggle list or not", async () => {
  mockMeResponse = { id: "u1", role: "user", role_id: "role-hr", must_set_password: false };
  mockRolesResponse = [{ id: "role-hr", name: "HR", permissions: [
    { module: "leave", view: true, create: false, edit: false, delete: false, approve: true, export: false },
  ] }];
  await mount();
  expect(seen.leaveView).toBe(true);
});

test("payroll still respects the company's module toggle (it IS in ALL_MODULE_IDS)", async () => {
  mockTenantResponse = { enabled_modules: ["dashboard", "attendance"] }; // payroll switched off company-wide
  mockMeResponse = { id: "u1", role: "user", role_id: "role-kiosk", must_set_password: false };
  mockRolesResponse = [{ id: "role-kiosk", name: "Kiosk", permissions: [
    { module: "payroll", view: true, create: true, edit: false, delete: false, approve: false, export: false },
  ] }];
  await mount();
  expect(seen.payrollView).toBe(false);
});

test("a Role with no hr-attendance grant still can't see the kiosk door", async () => {
  mockMeResponse = { id: "u1", role: "user", role_id: "role-other", must_set_password: false };
  mockRolesResponse = [{ id: "role-other", name: "Other", permissions: [] }];
  await mount();
  expect(seen.hrAttendanceView).toBe(false);
});

test("one combined call fills profile, company and Roles; the separate calls are not made", async () => {
  mockBootResponse = { user: { id: "u1", role: "user", role_id: "role-kiosk", must_set_password: false },
    tenant: mockTenantResponse, roles: mockRolesResponse };
  await mount();
  expect(seen.hrAttendanceView).toBe(true);
  expect(mockCalls).toEqual(["/bootstrap"]);
});

test("without the combined call (older server) the three separate calls still load the app", async () => {
  mockMeResponse = { id: "u1", role: "user", role_id: "role-kiosk", must_set_password: false };
  await mount();
  expect(seen.hrAttendanceView).toBe(true);
  expect(mockCalls).toEqual(["/bootstrap", "/auth/me", "/tenants/me", "/roles"]);
});

test("an account still choosing its password loads nothing beyond its profile", async () => {
  mockBootResponse = { user: { id: "u1", role: "user", must_set_password: true } };
  await mount();
  expect(mockCalls).toEqual(["/bootstrap"]);
});

test("Vendor Orders follows the company switch of its page, not a module id the list never holds", async () => {
  mockMeResponse = { id: "u1", role: "admin", must_set_password: false };
  mockTenantResponse = { enabled_modules: ["dashboard", "manufacturer-orders"] };
  await mount();
  expect(seen.vendorOrdersEdit).toBe(true);
});

test("Vendor Orders is off when the company switched its page off", async () => {
  mockMeResponse = { id: "u1", role: "admin", must_set_password: false };
  mockTenantResponse = { enabled_modules: ["dashboard"] };
  await mount();
  expect(seen.vendorOrdersEdit).toBe(false);
});

test("Catalogues and rebranding open with the Documents & Catalogues grant alone, no Quotations needed", async () => {
  mockTenantResponse = { enabled_modules: ["dashboard", "quotes"] };   // the server never lists "documents"
  mockMeResponse = { id: "u1", role: "user", role_id: "role-it", must_set_password: false };
  mockRolesResponse = [{ id: "role-it", name: "IT", permissions: [
    { module: "documents", view: true, create: true, edit: false, delete: false, approve: false, export: false },
  ] }];
  await mount();
  expect(seen.documentsView).toBe(true);
  expect(seen.documentsCreate).toBe(true);
});

test("Catalogues follow the company's Quotations switch, and stay shut without the documents grant", async () => {
  mockTenantResponse = { enabled_modules: ["dashboard"] };              // Quotations switched off company-wide
  mockMeResponse = { id: "u1", role: "user", role_id: "role-it", must_set_password: false };
  mockRolesResponse = [{ id: "role-it", name: "IT", permissions: [
    { module: "documents", view: true, create: true, edit: false, delete: false, approve: false, export: false },
  ] }];
  await mount();
  expect(seen.documentsView).toBe(false);
});

test("a Role with Quotations but no documents grant no longer sees Catalogues (the server refuses its lists)", async () => {
  mockTenantResponse = { enabled_modules: ["dashboard", "quotes"] };
  mockMeResponse = { id: "u1", role: "user", role_id: "role-q", must_set_password: false };
  mockRolesResponse = [{ id: "role-q", name: "Q", permissions: [
    { module: "quotes", view: true, create: true, edit: true, delete: false, approve: false, export: false },
  ] }];
  await mount();
  expect(seen.documentsView).toBe(false);
});
