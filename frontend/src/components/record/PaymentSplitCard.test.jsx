import React, { act } from "react";
import { createRoot } from "react-dom/client";
import api from "@/lib/api";
import PaymentSplitCard from "./PaymentSplitCard";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), delete: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), warning: jest.fn() } }));
jest.mock("@/components/record/RecordPage", () => ({ RelatedCard: ({ title, children, testid }) => <section data-testid={testid}><h4>{title}</h4>{children}</section> }));
jest.mock("@/components/CurrencyInput", () => ({ __esModule: true,
  default: ({ value, onChange, testId }) => <input data-testid={testId} value={value} onChange={(e) => onChange(Number(e.target.value))} /> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const VIEW = {
  value: 590000, tax_total: 90000, plan: null, can_edit: true, cash_limit: 200000, warnings: [],
  legs: { bank: { planned: null, received: 100000, due: null, over: 0 }, cash: { planned: null, received: 0, due: null, over: 0 } },
};

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
const q = (id) => el.querySelector(`[data-testid=${id}]`);
const type = (node, value) => {
  const setter = Object.getOwnPropertyDescriptor(node.constructor.prototype, "value").set;
  setter.call(node, value);
  node.dispatchEvent(new Event("input", { bubbles: true }));
};

test("shows receipts by mode, and the cash part is whatever the bank part leaves of the full value", async () => {
  api.get.mockResolvedValue({ data: VIEW });
  api.put.mockResolvedValue({ data: { ...VIEW, plan: { bank: 500000, cash: 90000, set_by: "Admin" },
    legs: { bank: { planned: 500000, received: 100000, due: 400000, over: 0 }, cash: { planned: 90000, received: 0, due: 90000, over: 0 } } } });
  await act(async () => root.render(<PaymentSplitCard saleId="S1" />));
  await flush();
  expect(api.get).toHaveBeenCalledWith("/sales/S1/payment-split", { skipCache: true });
  expect(el.textContent).toMatch(/No split set/);
  await act(async () => q("payment-split-edit").click());
  await act(async () => type(q("payment-split-bank"), "500000"));
  expect(q("payment-split-cash").textContent).toMatch(/90,000/);
  await act(async () => q("payment-split-save").click());
  await flush();
  expect(api.put).toHaveBeenCalledWith("/sales/S1/payment-split", { bank: 500000, cash: 90000 });
  expect(el.textContent).toMatch(/4,?00,000 due/);
});

test("no edit button without the permission, and warnings are shown", async () => {
  api.get.mockResolvedValue({ data: { ...VIEW, can_edit: false, warnings: ["Section 269ST warning"] } });
  await act(async () => root.render(<PaymentSplitCard saleId="S1" />));
  await flush();
  expect(q("payment-split-warning").textContent).toMatch(/Section 269ST warning/);
  expect(q("payment-split-edit")).toBeNull();
});
