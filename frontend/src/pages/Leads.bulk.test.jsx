import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Leads from "./Leads";
import api from "@/lib/api";

// Bulk actions on Leads (docs/BULK_ACTIONS.md): tick rows, pick an action and its value, confirm with the count, and
// the bar shows what changed and what was skipped and why. "Select all N that match" reads the ids from the server.
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({
  Link: ({ to, children, ...p }) => <a href={to} data-testid={p["data-testid"]}>{children}</a>, useNavigate: () => jest.fn(),
  useSearchParams: () => [new URLSearchParams(), jest.fn()],
}));
jest.mock("@/components/Topbar", () => ({ subtitle }) => <div data-testid="topbar-subtitle">{subtitle}</div>);
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/components/ColumnFilters", () => () => null);
jest.mock("@/components/CsvImportModal", () => () => null);
jest.mock("@/components/RemarksTimeline", () => () => null);
jest.mock("@/components/CustomFieldInput", () => () => null);
jest.mock("@/components/ListViewPicker", () => () => null);
jest.mock("@/components/forms/FormDialog", () => () => null);
jest.mock("@/components/WhatsAppButton", () => () => null);
jest.mock("@/components/DivisionPicker", () => ({ __esModule: true, default: () => null, divisionsOf: (r) => r.divisions || [] }));
jest.mock("@/components/LostReasonDialog", () => ({ useWhyLost: () => (fn) => fn({}) }));
jest.mock("@/components/OpenLeadDialog", () => ({ useOpenLeadCheck: () => [(fn) => fn({}), null] }));
jest.mock("@/hooks/useWorkflow", () => ({ __esModule: true, default: () => ({ labels: ["New", "Won", "Lost"], stages: [],
  stageOf: (s) => ({ New: { terminal: false }, Won: { terminal: true, won: true }, Lost: { terminal: true, won: false } })[s] || null, isKnownStage: () => true, probabilityOf: () => null }), stageErrorMessage: () => "" }));
jest.mock("@/hooks/useColumnFilters", () => () => ({ apply: (r) => r, values: {}, active: [], setValues: () => {} }));
jest.mock("@/hooks/useCustomFields", () => () => ({ defs: [], fields: [] }));
jest.mock("@/hooks/useListViews", () => ({ __esModule: true,
  default: () => ({ views: [], current: { id: "all", scope: "all", filters: {} }, recentIds: [], markViewed: () => {},
    select: () => {}, applied: () => {} }),
  viewIsDirty: () => false }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisions: [], divisionLabel: "Division" }) }));
jest.mock("@/components/PicklistSelect", () => ({ value, onChange, testId }) => (
  <select data-testid={testId} value={value} onChange={(e) => onChange(e.target.value)}>
    <option value="">-</option><option value="Price too high">Price too high</option>
  </select>
));
jest.mock("sonner", () => ({ toast: Object.assign(jest.fn(), { success: jest.fn(), error: jest.fn(), warning: jest.fn() }) }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "Desk", role: "admin" }, canDo: () => true }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const lead = (n) => ({ id: `L${n}`, name: `ZZ Lead ${n}`, phone: `90000000${n}`, stage: "New", value: 100, date: "2026-12-01" });
const params = (u) => Object.fromEntries(new URLSearchParams(u.split("?")[1]));

let root;
beforeEach(() => {
  localStorage.clear();
  api.get.mockImplementation((url) => {
    if (url.startsWith("/leads?")) {
      const p = params(url);
      if (p.ids_only) return Promise.resolve({ data: { ids: Array.from({ length: 120 }, (_, i) => `L${i + 1}`), total: 120, capped: false } });
      const start = (Number(p.page) - 1) * 50;
      return Promise.resolve({ data: { rows: Array.from({ length: Math.min(50, 120 - start) }, (_, i) => lead(start + i + 1)),
        total: 120, value_total: 12000, page: Number(p.page), size: 50 } });
    }
    if (url === "/staff") return Promise.resolve({ data: [{ id: "u2", name: "Kiran", username: "kiran" }] });
    if (url === "/teams") return Promise.resolve({ data: [{ id: "tm1", name: "ZZ South" }] });
    return Promise.resolve({ data: url.startsWith("/leads/filter-options") ? {} : [] });
  });
  api.post.mockImplementation((url, body) => Promise.resolve({ data: {
    batch_id: "b1", action: body.action, done: body.ids.slice(1).map((id) => ({ id, name: id })),
    skipped: [{ id: body.ids[0], name: "ZZ Lead 1", reason: "Fill in Location before moving to 'Won'." }],
    held_messages: [{ record_id: body.ids[1], record: "ZZ Lead 2", message: "lead_assigned" }],
  } }));
});
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Leads />); });
  await act(async () => {});
};
const choose = async (sel, value) => {
  const el = $(sel);
  const setValue = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set;
  await act(async () => { setValue.call(el, value); el.dispatchEvent(new Event("change", { bubbles: true })); });
};
const click = async (sel) => { await act(async () => { $(sel).click(); }); await act(async () => {}); };

test("tick leads, change the owner after confirming, and see what changed and what was skipped", async () => {
  await mount();
  expect($("[data-testid=lead-bulk-bar]")).toBeNull();
  await click("[data-testid=lead-select-L1]");
  await click("[data-testid=lead-select-L2]");
  expect($("[data-testid=lead-bulk-count]").textContent).toBe("2 selected");
  await choose("[data-testid=lead-bulk-action]", "owner");
  expect($("[data-testid=lead-bulk-apply]").disabled).toBe(true);
  await choose("[data-testid=lead-bulk-owner]", "u2");
  await click("[data-testid=lead-bulk-apply]");
  expect($("[data-testid=lead-bulk-confirm]").textContent).toContain("Give 2 leads to Kiran?");
  expect(api.post).not.toHaveBeenCalled();
  await click("[data-testid=lead-bulk-confirm-yes]");
  expect(api.post).toHaveBeenCalledWith("/leads/bulk", { ids: ["L1", "L2"], action: "owner", value: "u2" });
  expect($("[data-testid=lead-bulk-result-line]").textContent).toBe("1 changed, 1 skipped, 1 customer message held back");
  expect($("[data-testid=lead-bulk-skipped]").textContent).toContain("ZZ Lead 1: Fill in Location");
  expect($("[data-testid=lead-bulk-held]").textContent).toContain("ZZ Lead 2");
  // The changed lead is unticked; the skipped one stays ticked to try again.
  expect($("[data-testid=lead-select-L2]").checked).toBe(false);
  expect($("[data-testid=lead-select-L1]").checked).toBe(true);
});

test("moving to a lost stage asks for the reason before it can be applied", async () => {
  await mount();
  await click("[data-testid=lead-select-L3]");
  await choose("[data-testid=lead-bulk-action]", "stage");
  await choose("[data-testid=lead-bulk-stage]", "Lost");
  expect($("[data-testid=lead-bulk-apply]").disabled).toBe(true);
  await choose("[data-testid=lead-bulk-lost-reason]", "Price too high");
  expect($("[data-testid=lead-bulk-apply]").disabled).toBe(false);
  await click("[data-testid=lead-bulk-apply]");
  await click("[data-testid=lead-bulk-confirm-yes]");
  expect(api.post.mock.calls[0][1]).toEqual({ ids: ["L3"], action: "stage", value: { stage: "Lost", lost_reason: "Price too high" } });
});

test("select the page, then every lead that matches", async () => {
  await mount();
  await click("[data-testid=lead-select-page]");
  expect($("[data-testid=lead-bulk-count]").textContent).toBe("50 selected");
  await click("[data-testid=lead-bulk-select-all]");
  const call = api.get.mock.calls.map(([u]) => u).find((u) => u.includes("ids_only=1"));
  expect(params(call)).toMatchObject({ page: "1", ids_only: "1" });
  expect($("[data-testid=lead-bulk-count]").textContent).toBe("120 selected");
  expect($("[data-testid=lead-bulk-select-all]")).toBeNull();
  await click("[data-testid=lead-bulk-clear]");
  expect($("[data-testid=lead-bulk-bar]")).toBeNull();
});

test("the follow-up date can be cleared as well as set", async () => {
  await mount();
  await click("[data-testid=lead-select-L3]");
  await choose("[data-testid=lead-bulk-action]", "follow_up");
  expect($("[data-testid=lead-bulk-apply]").disabled).toBe(true);
  await click("[data-testid=lead-bulk-date-clear]");
  expect($("[data-testid=lead-bulk-date]").disabled).toBe(true);
  expect($("[data-testid=lead-bulk-apply]").disabled).toBe(false);
  await click("[data-testid=lead-bulk-apply]");
  expect($("[data-testid=lead-bulk-confirm]").textContent).toContain("Clear the follow-up date of 1 lead?");
  await click("[data-testid=lead-bulk-confirm-yes]");
  expect(api.post.mock.calls[0][1]).toEqual({ ids: ["L3"], action: "follow_up", value: "" });
});
