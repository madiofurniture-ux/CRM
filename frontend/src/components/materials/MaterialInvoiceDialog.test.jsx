import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MaterialInvoiceDialog from "./MaterialInvoiceDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const PLAN = {
  draft_id: "d1", division: "MAP", invoice_no: "AC/26-27/9", invoice_date: "2026-11-20", vendor: { id: "v1", name: "Acme" },
  vendor_name: "ACME COLOUR WORKS", vendor_gstin: "27AAACD1234E1Z5", po: { id: "po1", po_no: "AF/26-27/77" },
  po_reference: "AF/26-27/77", duplicate: null, notes: ["This invoice quotes purchase order AF/26-27/77."], units: ["pcs", "cont"],
  subtotal: 11000, grand_total: 12980, markup: 2.6,
  lines: [
    { description: "Wall Texture Base 20kg", qty: 10, rate: 1000, unit: "cont", unit_known: true, hsn: "3209", tax_pct: 18,
      discount_pct: 0, is_charge: false, batch: "B1", landing_cost: 1000, match: null,
      new_item: { sku: "MAP-0002", name: "Wall Texture Base 20kg", category: "", mrp: 2600 } },
    { description: "Clear Coat Matt 1 Kg", qty: 4, rate: 250, unit: "cont", unit_known: true, hsn: "3209", tax_pct: 18,
      discount_pct: 0, is_charge: false, batch: "", landing_cost: 250, match: { id: "i1", sku: "MAP-0001", name: "Clear Coat" },
      new_item: { sku: "MAP-0003", name: "Clear Coat Matt 1 Kg", category: "", mrp: 700 } },
  ],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);

const open = async (plan) => {
  api.get.mockResolvedValue({ data: { rows: [{ id: "i1", sku: "MAP-0001", name: "Clear Coat", on_hand: 6, unit: "cont" }] } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  const onDone = jest.fn();
  await act(async () => { root.render(<MaterialInvoiceDialog onClose={jest.fn()} onDone={onDone} />); });
  api.post.mockResolvedValueOnce({ data: plan });
  const input = $("[data-testid=mi-file]");
  Object.defineProperty(input, "files", { value: [new File(["x"], "inv.pdf", { type: "application/pdf" })], configurable: true });
  await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
  return onDone;
};

test("reads the invoice, shows what was found and saves the checked lines", async () => {
  const onDone = await open(PLAN);
  expect(api.post.mock.calls[0][0]).toBe("/material-receipts/read");
  expect($("[data-testid=mi-notes]").textContent).toContain("AF/26-27/77");
  expect($("[data-testid=mi-invoice-no]").value).toBe("AC/26-27/9");
  api.post.mockResolvedValueOnce({ data: { receipt_no: "MR-2611-001", invoice_no: "AC/26-27/9" } });
  await act(async () => { $("[data-testid=mi-save]").click(); });
  const [url, body] = api.post.mock.calls[1];
  expect(url).toBe("/material-receipts");
  expect(body).toMatchObject({ draft_id: "d1", vendor_id: "v1", po_id: "po1", invoice_no: "AC/26-27/9", division: "MAP" });
  expect(body.lines[0]).toMatchObject({ item_id: "", sku: "MAP-0002", batch: "B1", unit: "cont", qty: 10, mrp_auto: true });
  expect(body.lines[1]).toMatchObject({ item_id: "i1", sku: "", name: "" });     // tops up the matched item
  expect(onDone).toHaveBeenCalled();
});

test("an invoice already loaded can't be saved again", async () => {
  await open({ ...PLAN, duplicate: { receipt_no: "MR-2611-001", created_by: "Accounts" } });
  expect($("[data-testid=mi-duplicate]").textContent).toContain("MR-2611-001");
  expect($("[data-testid=mi-save]").disabled).toBe(true);
});

test("an invoice against an issued PO can mark the PO received", async () => {
  await open({ ...PLAN, po: { id: "po1", po_no: "AF/26-27/77", status: "Issued" } });
  expect($("[data-testid=mi-po-complete]").checked).toBe(true);
  api.post.mockResolvedValueOnce({ data: { receipt_no: "MR-2611-001", invoice_no: "AC/26-27/9" } });
  await act(async () => { $("[data-testid=mi-save]").click(); });
  expect(api.post.mock.calls[1][1]).toMatchObject({ po_id: "po1", po_complete: true });
});
