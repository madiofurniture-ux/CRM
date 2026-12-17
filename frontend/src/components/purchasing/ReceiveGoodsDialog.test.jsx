import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ReceiveGoodsDialog from "./ReceiveGoodsDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; });
const $ = (sel) => document.querySelector(sel);
const LINE = { index: 0, description: "ZZ table", qty: 4, received: 0, remaining: 4, landing_cost: null,
  linked: { sku: "ZZ-TABLE", name: "ZZ table", qty: 3 }, new_item: { sku: "", name: "" } };

async function mount(plan) {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/inventory" ? [] : plan }));
  api.post.mockResolvedValue({ data: { created_items: [] } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<ReceiveGoodsDialog poId="po1" onClose={() => {}} onDone={() => {}} />); });
  await act(async () => {});
}

test("with two sites, goods go to the site picked, starting on the PO's last one", async () => {
  await mount({ po_no: "AF/26-27/9", lines: [LINE], categories: [], site_id: "bollaram",
    sites: [{ id: "kondapur", name: "Kondapur Showroom", default: true }, { id: "bollaram", name: "Bollaram Godown" }] });
  const sel = $("[data-testid=receive-site]");
  expect(sel.value).toBe("bollaram");
  await act(async () => {
    sel.value = "kondapur";
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await act(async () => { $("[data-testid=receive-save]").click(); });
  expect(api.post).toHaveBeenCalledWith("/purchase-orders/po1/receive",
    { lines: [{ index: 0, qty: 4 }], markup: null, site_id: "kondapur" }, { timeout: 180000 });
});

test("with one site there is nothing to pick", async () => {
  await mount({ po_no: "AF/26-27/9", lines: [LINE], categories: [], site_id: "main",
    sites: [{ id: "main", name: "Main store", default: true }] });
  expect($("[data-testid=receive-site]")).toBeNull();
});

test("the vendor's invoice number and bill date go with the receipt", async () => {
  await mount({ po_no: "AF/26-27/9", lines: [LINE], categories: [], site_id: "main",
    sites: [{ id: "main", name: "Main store", default: true }] });
  const type = (el, v) => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    setter.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  };
  await act(async () => {
    type($("[data-testid=receive-vendor-invoice]"), " INV-778 ");
    type($("[data-testid=receive-bill-date]"), "2026-12-16");
  });
  await act(async () => { $("[data-testid=receive-save]").click(); });
  expect(api.post).toHaveBeenCalledWith("/purchase-orders/po1/receive",
    { lines: [{ index: 0, qty: 4 }], markup: null, vendor_invoice_no: "INV-778", bill_date: "2026-12-16" }, { timeout: 180000 });
});
