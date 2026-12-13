import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ReceiveGoodsDialog from "./ReceiveGoodsDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const PLAN = {
  po_id: "po1", po_no: "PO-1", status: "Issued", markup: 2, categories: [], loaded_by_invoice: "",
  lines: [{ index: 0, description: "Dining chair CH-77", qty: 3, received: 0, remaining: 3, unit: "box", per_unit: 1,
            stock_unit: "", is_charge: false, landing_cost: 12000, linked: null, match: null,
            new_item: { sku: "CH-1", name: "Dining chair CH-77", model_no: "", category: "", mrp: 24000 } }],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);
const type = (el, v) => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  setter.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
};

const open = async (plan) => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.includes("receive-plan") ? plan : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<ReceiveGoodsDialog poId="po1" onClose={jest.fn()} onDone={jest.fn()} />); });
};

test("boxes ordered, pieces stocked: sends the conversion and re-price choice", async () => {
  await open(PLAN);
  await act(async () => { type($("[data-testid=receive-per-unit-0]"), "4"); });
  await act(async () => { type($("[data-testid=receive-stock-unit-0]"), "pcs"); });
  expect($("[data-testid=receive-stock-qty-0]").textContent).toContain("12");
  expect($("[data-testid=receive-mrp-0]").value).toBe("6000");             // 12,000 / 4 × 2
  await act(async () => { $("[data-testid=receive-reprice]").click(); });
  api.post.mockResolvedValueOnce({ data: { created_items: [{ sku: "CH-1" }], repriced_items: [] } });
  await act(async () => { $("[data-testid=receive-save]").click(); });
  const [url, body] = api.post.mock.calls[0];
  expect(url).toBe("/purchase-orders/po1/receive");
  expect(body).toMatchObject({ markup: 2, reprice_existing: true });
  expect(body.lines[0]).toMatchObject({ index: 0, qty: 3, per_unit: 4, stock_unit: "pcs" });
});

test("a PO loaded from the vendor's invoice has nothing to receive", async () => {
  await open({ ...PLAN, loaded_by_invoice: "MR-2612-001" });
  expect($("[data-testid=receive-loaded-by-invoice]").textContent).toContain("MR-2612-001");
  expect($("[data-testid=receive-save]")).toBeNull();
});
