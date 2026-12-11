import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AmendOrderDialog from "./AmendOrderDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/components/ProductPicker", () => ({
  __esModule: true,
  default: ({ onPick }) => <button type="button" data-testid="picker-stub" onClick={() => onPick({ sku: "CH-1", name: "Accent chair", mrp: 5000 })}>pick</button>,
  rateFromMrp: (m) => Number(m) || 0,
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, host;
beforeEach(() => { jest.useFakeTimers(); });
afterEach(() => {
  if (root) act(() => root.unmount());
  root = null; document.body.innerHTML = ""; jest.clearAllMocks(); jest.useRealTimers();
});

const FORM = {
  sale: { id: "S1", sale_no: "SO-2612-01", customer: "Anita Rao", value: 118000, paid: 20000, amendment_count: 2, division: "Furniture" },
  lines: [
    { id: "ln1", description: "Sofa 3 seater", sku: "SOFA-1", qty: 2, rate: 40000, amount: 80000, on_challans: 1, on_po: "" },
    { id: "ln2", description: "Coffee table", qty: 1, rate: 20000, amount: 20000, on_challans: 0, on_po: "PO/12" },
  ],
  terms: { discount: 0, discount_pct: 0, transport: 0, deal_price: null, deal_price_basis: "incl" },
  blockers: [], draft_invoices: [],
};
const PREVIEW = {
  lines: [{ amount: 120000 }, { amount: 20000 }], totals: { subtotal: 140000, tax_total: 25200, discount: 0, transport: 0 },
  value_before: 118000, value_after: 165200, paid: 20000, balance: 145200, problems: [],
  warnings: ["Coffee table is already on PO/12"], changes: [{ kind: "changed", line_id: "ln1" }],
  summary: "Order value ₹118,000 → ₹165,200. Sofa 3 seater: qty 2 → 3",
};
const $ = (sel) => document.querySelector(sel);

async function open(form = FORM) {
  api.get.mockResolvedValue({ data: form });
  api.post.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/preview") ? PREVIEW : { amendment: { amendment_no: 3 } } }));
  const onSaved = jest.fn();
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<AmendOrderDialog saleId="S1" onClose={jest.fn()} onSaved={onSaved} />); });
  return onSaved;
}

function type(el, value) {
  const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
  setter.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

test("staff change a quantity, see the new value from the server and save it with a reason", async () => {
  const onSaved = await open();
  expect(api.get).toHaveBeenCalledWith("/sales/S1/amend", { skipCache: true });
  expect($("[data-testid=amend-line-0]").textContent).toContain("1 on delivery challans");
  expect($("[data-testid=amend-line-1]").textContent).toContain("on PO/12");

  await act(async () => { type($("[data-testid=amend-qty-0]"), "3"); });
  await act(async () => { jest.advanceTimersByTime(400); });
  const [url, body] = api.post.mock.calls.at(-1);
  expect(url).toBe("/sales/S1/amend/preview");
  expect(body.lines[0]).toEqual({ id: "ln1", description: "Sofa 3 seater", qty: 3, rate: 40000, unit: "" });
  expect($("[data-testid=amend-new-value]").textContent).toContain("1,65,200");
  expect($("[data-testid=amend-warning]").textContent).toContain("PO/12");

  expect($("[data-testid=amend-save]").disabled).toBe(true);                 // a reason is needed
  await act(async () => { type($("[data-testid=amend-reason]"), "Customer wants one more sofa"); });
  expect($("[data-testid=amend-save]").disabled).toBe(false);
  await act(async () => { $("[data-testid=amend-save]").click(); });
  const [saveUrl, saved] = api.post.mock.calls.at(-1);
  expect(saveUrl).toBe("/sales/S1/amend");
  expect(saved.reason).toBe("Customer wants one more sofa");
  expect(saved.base_amendment_count).toBe(2);
  expect(onSaved).toHaveBeenCalled();
});

test("lines can be added from stock and taken off", async () => {
  await open();
  await act(async () => { $("[data-testid=amend-add-product]").click(); });
  await act(async () => { $("[data-testid=picker-stub]").click(); });
  await act(async () => { $("[data-testid=amend-remove-1]").click(); });
  await act(async () => { jest.advanceTimersByTime(400); });
  const body = api.post.mock.calls.at(-1)[1];
  expect(body.lines.map((l) => l.id || l.sku)).toEqual(["ln1", "CH-1"]);
  expect(body.lines[1]).toMatchObject({ sku: "CH-1", description: "Accent chair", qty: 1, rate: 5000 });
});

test("a problem from the server keeps Save off", async () => {
  await open();
  api.post.mockResolvedValue({ data: { ...PREVIEW, problems: ["Record the refund first"] } });
  await act(async () => { type($("[data-testid=amend-reason]"), "Price drop"); });
  await act(async () => { jest.advanceTimersByTime(400); });
  expect($("[data-testid=amend-problem]").textContent).toContain("Record the refund first");
  expect($("[data-testid=amend-save]").disabled).toBe(true);
});

test("an order that can't be amended says why and offers no form", async () => {
  await open({ ...FORM, blockers: ["Tax invoice INV-9 has already been issued for this order."] });
  expect($("[data-testid=amend-blocked]").textContent).toContain("INV-9");
  expect($("[data-testid=amend-save]")).toBeNull();
  await act(async () => { jest.advanceTimersByTime(400); });
  expect(api.post).not.toHaveBeenCalled();
});
