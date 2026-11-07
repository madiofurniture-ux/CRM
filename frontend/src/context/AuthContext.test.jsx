// "leave" and "hr-attendance" are deliberately absent from server.py's ALL_MODULE_IDS — a company
// can never toggle them, api_hr.py's own admin/accountant/Role grant is the only gate. That means
// tenant.enabled_modules (server's effective_enabled_modules) can never list them either. canAccess's
// tenant.enabled_modules check must not apply to them, or a Role grant for "hr-attendance" (the kiosk
// grant, e.g. reception) would always be refused — exactly what happened before this fix: the
// Helpers tab in Attendance.jsx never rendered for a role_id account no matter what the Role granted.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { AuthProvider, useAuth } from "./AuthContext";

jest.mock("@/lib/theme", () => ({ applyTenantTheme: () => {} }));

let mockMeResponse;
let mockTenantResponse;
let mockRolesResponse;
jest.mock("@/lib/api", () => ({
  __esModule: true,
  default: {
    get: (path) => {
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
