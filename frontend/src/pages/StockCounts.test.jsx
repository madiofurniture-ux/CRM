import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StockCounts from "./StockCounts";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() } }));
// react-router-dom v7 doesn't load under this Jest setup; a plain anchor stands in for Link (as in QuotationPanel.test).
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), message: jest.fn() } }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title }) => <h1>{title}</h1> }));
jest.mock("@/components/EmptyState", () => ({ __esModule: true, default: ({ title }) => <p>{title}</p> }));
jest.mock("@/components/StaffPicker", () => ({ __esModule: true, default: () => <span /> }));
let mockUser = { id: "s1", role: "user" };
let mockRights = { edit: true, approve: false };
jest.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ user: mockUser, canDo: (_m, action) => action === "view" || !!mockRights[action] }),
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

const line = (sku, extra = {}) => ({
  inventory_id: `i-${sku}`, sku, name: `ZZ ${sku}`, location: "Ground Floor", unit: "pcs", system_qty: null,
  counted_qty: null, difference: null, note: "", counted_by_id: "", ...extra,
});
const summary = (lines) => {
  const done = lines.filter((l) => l.difference != null);
  return { lines: lines.length, counted: done.length, not_counted: lines.length - done.length,
    with_difference: done.filter((l) => l.difference).length,
    short: -done.reduce((a, l) => a + Math.min(l.difference, 0), 0), over: done.reduce((a, l) => a + Math.max(l.difference, 0), 0) };
};
const count = (status, lines, extra = {}) => ({
  id: "c1", count_no: "SC/26-27/0001", title: "Ground Floor", status, date: "2026-10-23", assigned_to: "Sana",
  approver: "Meera", lines, summary: summary(lines), submitted_by_id: status === "Draft" ? "" : "s1", ...extra,
});

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks();
  mockUser = { id: "s1", role: "user" }; mockRights = { edit: true, approve: false }; });
const $ = (sel) => document.querySelector(sel);
const mount = async (sheet) => {
  api.get.mockImplementation((url) => Promise.resolve({
    data: url === "/stock-counts" ? [{ ...sheet, lines: undefined }] : sheet,
  }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<StockCounts />); });
  await act(async () => { $("[data-testid=sc-row-c1]").click(); });
};
const type = async (el, value) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};

test("counting saves each number when the box is left, then the sheet is sent for approval", async () => {
  const lines = [line("ZZ-CHAIR"), line("ZZ-TABLE")];
  await mount(count("Draft", lines));
  expect($("[data-testid=sc-summary]").textContent).toContain("0 of 2 counted");
  expect($("[data-testid=sc-send]").disabled).toBe(true);                       // nothing counted yet

  const after = count("Draft", [line("ZZ-CHAIR", { counted_qty: 8, system_qty: 10, difference: -2, counted_by_id: "s1" }), lines[1]]);
  api.put.mockResolvedValue({ data: after });
  const box = $("[data-testid=sc-qty-ZZ-CHAIR]");
  await type(box, "8");
  await act(async () => { box.dispatchEvent(new FocusEvent("focusout", { bubbles: true })); });
  expect(api.put).toHaveBeenCalledWith("/stock-counts/c1/lines", { lines: [{ inventory_id: "i-ZZ-CHAIR", counted_qty: "8" }] });
  expect($("[data-testid=sc-diff-ZZ-CHAIR]").textContent).toContain("CRM showed 10 · -2");
  expect($("[data-testid=sc-summary]").textContent).toContain("2 short");

  await act(async () => { box.dispatchEvent(new FocusEvent("focusout", { bubbles: true })); });
  expect(api.put).toHaveBeenCalledTimes(1);                                      // unchanged: not saved again

  api.post.mockResolvedValue({ data: count("Counted", after.lines) });
  await act(async () => { $("[data-testid=sc-send]").click(); });
  expect(api.post).toHaveBeenCalledWith("/stock-counts/c1/stage", { stage: "Counted" });
  expect($("[data-testid=sc-qty-ZZ-CHAIR]")).toBeNull();                         // a sent sheet is read-only
  expect($("[data-testid=sc-approve]")).toBeNull();
  expect($("[data-testid=sc-waiting]").textContent).toContain("Waiting for someone allowed");
});

test("an approver who didn't count it sees what will change, then approves", async () => {
  mockUser = { id: "m1", role: "user" };
  mockRights = { edit: true, approve: true };
  const lines = [line("ZZ-CHAIR", { counted_qty: 8, system_qty: 10, difference: -2, counted_by_id: "s1" }),
    line("ZZ-TABLE", { counted_qty: 5, system_qty: 5, difference: 0, counted_by_id: "s1" }), line("ZZ-LAMP")];
  await mount(count("Counted", lines));
  await act(async () => { $("[data-testid=sc-approve]").click(); });
  expect($("[data-testid=sc-approve-list]").textContent).toBe("ZZ-CHAIR ZZ ZZ-CHAIR: -2");
  expect(document.body.textContent).toContain("1 item(s) weren't counted and stay as they are");
  api.post.mockResolvedValue({ data: count("Approved", lines, { approved_by: "Meera",
    adjustments: [{ sku: "ZZ-CHAIR", qty: -2, movement_no: "MV-2610-001" }] }) });
  await act(async () => { $("[data-testid=sc-approve-confirm]").click(); });
  expect(api.post).toHaveBeenCalledWith("/stock-counts/c1/stage", { stage: "Approved" });
  expect($("[data-testid=sc-approved]").textContent).toContain("1 adjustment(s) on the Stock Ledger");
});

test("whoever counted it can't decide it, and a rejection needs a reason", async () => {
  mockRights = { edit: true, approve: true };
  const lines = [line("ZZ-CHAIR", { counted_qty: 8, system_qty: 10, difference: -2, counted_by_id: "s1" })];
  await mount(count("Counted", lines));
  expect($("[data-testid=sc-approve]")).toBeNull();
  expect($("[data-testid=sc-waiting]").textContent).toContain("You counted this one");
  act(() => root.unmount()); root = undefined; document.body.innerHTML = "";

  mockUser = { id: "m1", role: "user" };
  await mount(count("Counted", lines));
  await act(async () => { $("[data-testid=sc-reject]").click(); });
  expect($("[data-testid=sc-reject-confirm]").disabled).toBe(true);
  api.post.mockResolvedValue({ data: count("Rejected", lines, { rejected_by: "Meera", reject_reason: "ZZ recount" }) });
  await act(async () => {
    const t = $("[data-testid=sc-reason]");
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(t, "ZZ recount");
    t.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { $("[data-testid=sc-reject-confirm]").click(); });
  expect(api.post).toHaveBeenCalledWith("/stock-counts/c1/stage", { stage: "Rejected", reason: "ZZ recount" });
  expect(document.body.textContent).toContain("Rejected by Meera: ZZ recount");
});
