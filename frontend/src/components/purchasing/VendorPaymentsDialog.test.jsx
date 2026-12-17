import React, { act } from "react";
import { createRoot } from "react-dom/client";
import VendorPaymentsDialog, { paymentModes } from "./VendorPaymentsDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/lib/requestId", () => ({ newRequestId: () => "req-1" }));
let mockAuth;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => mockAuth }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; });
const $ = (sel) => document.querySelector(sel);
const PO = { id: "po1", po_no: "PO-001", status: "Received" };
const INFO = { po_id: "po1", po_no: "PO-001", status: "Received", value: 1000, paid: 400, paid_cashbook: 0,
  balance: 600, payments: [{ id: "vp1", amount: 400, date: "2026-12-01", mode: "Bank", kind: "advance" }] };

function auth({ create = true, approve = false, cash = false } = {}) {
  mockAuth = {
    canDo: (m, a) => m === "cashbook" && (a === "view" || (a === "create" && create) || (a === "approve" && approve)),
    hasSpecial: (k) => k === "view_cash" && cash,
  };
}

async function mount(info = INFO) {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/cashbooks" ? [] : info }));
  api.post.mockResolvedValue({ data: { id: "vp2" } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<VendorPaymentsDialog po={PO} onClose={() => {}} onDone={() => {}} />); });
  await act(async () => {});
}

function type(el, v) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  setter.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

test("cash is offered only to people who may see cash", () => {
  expect(paymentModes(false)).toEqual(["Bank", "UPI", "Cheque"]);
  expect(paymentModes(true)).toContain("Cash");
});

test("shows what is paid and records a payment up to the balance", async () => {
  auth();
  await mount();
  expect($("[data-testid=vp-balance]").textContent).toContain("600");
  expect($("[data-testid=vp-row-vp1]")).not.toBeNull();
  expect([...$("[data-testid=vp-mode]").options].map((o) => o.value)).toEqual(["Bank", "UPI", "Cheque"]);
  expect($("[data-testid=vp-cancel-vp1]")).toBeNull();
  await act(async () => { type($("[data-testid=vp-amount]"), "700"); });
  expect($("[data-testid=vp-too-much]")).not.toBeNull();
  expect($("[data-testid=vp-record]").disabled).toBe(true);
  await act(async () => { type($("[data-testid=vp-amount]"), "600"); });
  await act(async () => { $("[data-testid=vp-record]").click(); });
  expect(api.post).toHaveBeenCalledWith("/purchase-orders/po1/vendor-payments",
    expect.objectContaining({ amount: 600, mode: "Bank", request_id: "req-1" }));
});

test("no form without cashbook create, and cancel only with approve", async () => {
  auth({ create: false, approve: true });
  await mount();
  expect($("[data-testid=vp-form]")).toBeNull();
  expect($("[data-testid=vp-cancel-vp1]")).not.toBeNull();
});

test("no form on a draft purchase order", async () => {
  auth();
  await mount({ ...INFO, status: "Draft" });
  expect($("[data-testid=vp-form]")).toBeNull();
});
