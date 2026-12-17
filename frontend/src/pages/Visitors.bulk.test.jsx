import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Visitors from "./Visitors";
import api from "@/lib/api";

// Bulk actions on Walk-ins (docs/BULK_ACTIONS.md): change who attends or the stage of the ticked walk-ins.
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn(), useSearchParams: () => [new URLSearchParams(), jest.fn()] }));
jest.mock("@/components/Topbar", () => () => null);
jest.mock("@/components/guide/GuideProvider", () => ({ EmptyTip: () => null }));
jest.mock("@/components/ColumnFilters", () => () => null);
jest.mock("@/components/products/ProductModal", () => () => null);
jest.mock("@/components/products/ShortlistPanel", () => () => null);
jest.mock("@/components/RemarksEditor", () => ({ __esModule: true, default: () => null, toRemarksArray: (r) => r || [] }));
jest.mock("@/components/DivisionPicker", () => ({ __esModule: true, default: () => null, divisionsOf: (r) => r.divisions || [] }));
jest.mock("@/hooks/useWorkflow", () => ({ __esModule: true, default: () => ({ labels: ["New", "Qualified", "Lost"],
  isKnownStage: () => true, stageOf: (s) => (s === "Lost" ? { terminal: true, won: false } : { terminal: false }) }),
  stageErrorMessage: () => "" }));
jest.mock("@/hooks/useColumnFilters", () => () => ({ apply: (r) => r }));
jest.mock("sonner", () => ({ toast: Object.assign(jest.fn(), { success: jest.fn(), error: jest.fn(), warning: jest.fn() }) }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "Desk" }, canDo: () => true, canAccess: () => true }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const walkin = (n) => ({ id: `V${n}`, name: `ZZ Walkin ${n}`, date: "2026-12-01", stage: "New", attend_person: "Desk" });
const DATA = { "/visitors": [walkin(1), walkin(2)], "/architects": [], "/staff": [{ id: "u2", name: "Kiran" }] };

let root;
beforeEach(() => {
  localStorage.clear();
  api.get.mockImplementation((url) => Promise.resolve({ data: DATA[url.split("?")[0]] ?? [] }));
  api.post.mockImplementation((url, body) => Promise.resolve({ data: {
    batch_id: "b1", action: body.action, done: [], skipped: body.ids.map((id) => ({ id, name: id, reason: "Fill in Requirement before moving to 'Qualified'." })),
    held_messages: [] } }));
});
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Visitors />); });
  await act(async () => {});
};
const choose = async (sel, value) => {
  const el = $(sel);
  const setValue = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set;
  await act(async () => { setValue.call(el, value); el.dispatchEvent(new Event("change", { bubbles: true })); });
};
const click = async (sel) => { await act(async () => { $(sel).click(); }); await act(async () => {}); };

test("restage ticked walk-ins and see the ones the stage rules refused", async () => {
  await mount();
  expect($("[data-testid=visitor-bulk-bar]")).toBeNull();
  await click("[data-testid=visitor-select-V1]");
  await click("[data-testid=visitor-select-V2]");
  await choose("[data-testid=visitor-bulk-action]", "stage");
  await choose("[data-testid=visitor-bulk-stage]", "Qualified");
  await click("[data-testid=visitor-bulk-apply]");
  expect($("[data-testid=visitor-bulk-confirm]").textContent).toContain("Move 2 walk-ins to Qualified?");
  await click("[data-testid=visitor-bulk-confirm-yes]");
  expect(api.post).toHaveBeenCalledWith("/visitors/bulk", { ids: ["V1", "V2"], action: "stage", value: { stage: "Qualified" } });
  expect($("[data-testid=visitor-bulk-result-line]").textContent).toBe("0 changed, 2 skipped");
  expect($("[data-testid=visitor-bulk-skipped]").textContent).toContain("Fill in Requirement");
});

test("change who attends uses the page's staff list", async () => {
  await mount();
  await click("[data-testid=visitor-select-page]");
  await choose("[data-testid=visitor-bulk-action]", "owner");
  expect([...$("[data-testid=visitor-bulk-owner]").options].map((o) => o.textContent)).toContain("Kiran");
  await choose("[data-testid=visitor-bulk-owner]", "u2");
  await click("[data-testid=visitor-bulk-apply]");
  expect($("[data-testid=visitor-bulk-confirm]").textContent).toContain("Give 2 walk-ins to Kiran?");
});

test("a walk-in keeps no lost reason, so moving walk-ins to Lost doesn't ask for one", async () => {
  await mount();
  await click("[data-testid=visitor-select-V1]");
  await choose("[data-testid=visitor-bulk-action]", "stage");
  await choose("[data-testid=visitor-bulk-stage]", "Lost");
  expect($("[data-testid=visitor-bulk-lost-reason]")).toBeNull();
  expect($("[data-testid=visitor-bulk-apply]").disabled).toBe(false);
  await click("[data-testid=visitor-bulk-apply]");
  await click("[data-testid=visitor-bulk-confirm-yes]");
  expect(api.post).toHaveBeenCalledWith("/visitors/bulk", { ids: ["V1"], action: "stage", value: { stage: "Lost" } });
});
