import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PoPaymentsPanel from "./PoPaymentsPanel";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
let mockCreate = true;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: (m, a) => a !== "create" || mockCreate }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, host;
const mount = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const pick = async (el, value) => {
  const set = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, "value").set;
  await act(async () => { set.call(el, value); el.dispatchEvent(new Event("change", { bubbles: true })); });
};
const q = (id) => document.querySelector(`[data-testid=${id}]`);
afterEach(() => { if (root) act(() => root.unmount()); root = null; document.body.innerHTML = ""; jest.clearAllMocks(); mockCreate = true; });

const INFO = {
  value: 11800, paid: 5000, pending: 0, balance: 6800, payment_state: "Part paid", can_pay: true,
  vendor_payments: [{ id: "vp1", date: "2026-12-10", kind: "advance", mode: "Bank", reference_no: "UTR1", amount: 5000, status: "Recorded" }],
  payments: [],
};

test("shows paid, balance and each payment, and records the balance as a payment", async () => {
  api.get.mockImplementation(async (url) => (url.startsWith("/cashbooks") ? { data: [{ id: "w1", name: "Petty cash", status: "ACTIVE" }] } : { data: INFO }));
  api.post.mockResolvedValue({ data: {} });
  const changed = jest.fn();
  await mount(<PoPaymentsPanel poId="P1" onChanged={changed} />);
  expect(api.get.mock.calls[0][0]).toBe("/purchase-orders/P1/payments");
  expect(q("po-paid-summary").textContent).toContain("6,800");
  expect(q("po-payment-state").textContent).toBe("Part paid");
  expect(q("po-payment-rows").textContent).toContain("Advance");
  expect(q("po-payment-rows").textContent).toContain("UTR1");
  await click(q("po-pay-open"));
  await pick(q("po-pay-mode"), "UPI");
  await pick(q("po-pay-kind"), "balance");
  await click(q("po-pay-save"));
  const [url, body] = api.post.mock.calls[0];
  expect(url).toBe("/purchase-orders/P1/vendor-payments");
  expect(body).toMatchObject({ amount: 6800, mode: "UPI", kind: "balance" });
  expect(body.request_id).toBeTruthy();
  expect(changed).toHaveBeenCalled();
});

test("without Cashbook create there is no Record payment", async () => {
  mockCreate = false;
  api.get.mockResolvedValue({ data: INFO });
  await mount(<PoPaymentsPanel poId="P1" />);
  expect(q("po-paid-summary")).not.toBeNull();
  expect(q("po-pay-open")).toBeNull();
});
