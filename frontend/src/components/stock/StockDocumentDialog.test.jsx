import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StockDocumentDialog from "./StockDocumentDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const PLAN = {
  reference: "Quotation Q/26/55", date: "2026-10-20", division: "Furniture", billing_pct: 100, markup: 2.6,
  categories: ["Sofas", "Chairs"], notes: [], document_total: 99000, vendor: { id: "v1", name: "ZZ Vendor", code: "V-01" },
  lines: [
    { index: 0, description: "Sofa 3 seater SF-100", qty: 2, rate: 30000, unit: "", hsn: "9401", tax_pct: 18, discount_pct: 0,
      is_charge: false, thumb: "", picture_id: "p1", landing_cost: 34500, match: null,
      new_item: { sku: "MF-0101", name: "Sofa 3 seater", model_no: "SF-100", category: "Sofas", mrp: 90000 } },
    { index: 1, description: "Transport charges", qty: 1, rate: 9000, unit: "", hsn: "", tax_pct: 18, discount_pct: 0,
      is_charge: true, thumb: "", picture_id: "", match: null, new_item: { sku: "", name: "", mrp: 0 } },
  ],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);

const mount = async () => {
  api.get.mockResolvedValue({ data: [] });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<StockDocumentDialog onClose={jest.fn()} onDone={jest.fn()} />); });
};

const chooseFile = async () => {
  api.post.mockResolvedValueOnce({ data: PLAN });
  const input = $("[data-testid=stock-doc-input]");
  const file = new File(["x"], "quote.pdf", { type: "application/pdf" });
  Object.defineProperty(input, "files", { value: [file], configurable: true });
  await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
};

test("reads the document, previews each item and loads the ticked ones", async () => {
  await mount();
  await chooseFile();
  expect(api.post.mock.calls[0][0]).toBe("/inventory/import-document/read");
  expect(document.body.textContent).toContain("Quotation Q/26/55");
  expect($("[data-testid=stock-doc-sku-0]").value).toBe("MF-0101");
  expect($("[data-testid=stock-doc-include-1]").disabled).toBe(true);            // a charge is never stock
  expect($("[data-testid=stock-doc-load]").textContent).toBe("Load 1 item");

  api.post.mockResolvedValueOnce({ data: { created: [{ id: "n1", sku: "MF-0101", name: "Sofa 3 seater" }], topped_up: [], stock_added: true } });
  await act(async () => { $("[data-testid=stock-doc-load]").click(); });
  const [url, body] = api.post.mock.calls[1];
  expect(url).toBe("/inventory/import-document/apply");
  expect(body).toMatchObject({ vendor_id: "v1", division: "Furniture", add_stock: true, reference: "Quotation Q/26/55" });
  expect(body.lines[0]).toMatchObject({ include: true, sku: "MF-0101", qty: 2, mrp: 90000, picture_id: "p1" });
  expect(body.lines[1]).toMatchObject({ include: false, is_charge: true });
  expect($("[data-testid=stock-doc-done]").textContent).toContain("1 new item created");
});

test("a new item without a code is refused before anything is sent", async () => {
  await mount();
  await chooseFile();
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call($("[data-testid=stock-doc-sku-0]"), "");
    $("[data-testid=stock-doc-sku-0]").dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { $("[data-testid=stock-doc-load]").click(); });
  expect(api.post).toHaveBeenCalledTimes(1);                                     // only the read
});

test("unticking every line leaves nothing to load", async () => {
  await mount();
  await chooseFile();
  await act(async () => { $("[data-testid=stock-doc-include-0]").click(); });
  expect($("[data-testid=stock-doc-load]").disabled).toBe(true);
});

test("a multiplier typed at loading re-prices the items, except a price typed by hand", async () => {
  await mount();
  await chooseFile();
  const type = async (sel, v) => act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call($(sel), v);
    $(sel).dispatchEvent(new Event("input", { bubbles: true }));
  });
  expect($("[data-testid=stock-doc-markup]").value).toBe("2.6");
  await type("[data-testid=stock-doc-markup]", "3");
  expect($("[data-testid=stock-doc-mrp-0]").value).toBe("103500");                 // 34,500 landing x 3
  await type("[data-testid=stock-doc-material-0]", "Pure leather");
  await type("[data-testid=stock-doc-dimensions-0]", "L-8.9*W-3.2*H-1.7");
  api.post.mockResolvedValueOnce({ data: { created: [], topped_up: [], stock_added: true } });
  await act(async () => { $("[data-testid=stock-doc-load]").click(); });
  let body = api.post.mock.calls[1][1];
  expect(body.markup).toBe(3);
  expect(body.lines[0]).toMatchObject({ mrp_auto: true, mrp: 103500, material_finish: "Pure leather", dimensions: "L-8.9*W-3.2*H-1.7" });
});

test("typing an MRP keeps it when the multiplier changes", async () => {
  await mount();
  await chooseFile();
  const type = async (sel, v) => act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call($(sel), v);
    $(sel).dispatchEvent(new Event("input", { bubbles: true }));
  });
  await type("[data-testid=stock-doc-mrp-0]", "99999");
  await type("[data-testid=stock-doc-markup]", "4");
  expect($("[data-testid=stock-doc-mrp-0]").value).toBe("99999");
  api.post.mockResolvedValueOnce({ data: { created: [], topped_up: [], stock_added: true } });
  await act(async () => { $("[data-testid=stock-doc-load]").click(); });
  expect(api.post.mock.calls[1][1].lines[0]).toMatchObject({ mrp_auto: false, mrp: 99999 });
});
