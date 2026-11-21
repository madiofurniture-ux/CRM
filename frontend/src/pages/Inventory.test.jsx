import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Inventory from "./Inventory";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a>,
  useSearchParams: () => [new URLSearchParams(), jest.fn()] }), { virtual: true });
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title, actions }) => <div><h1>{title}</h1>{actions}</div> }));
jest.mock("@/components/TallyStockCompare", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/stock/StockPictures", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/stock/BulkPicturesDialog", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/PicklistSelect", () => ({ __esModule: true, default: () => <select /> }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "a1", role: "admin" }, canDo: () => true }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const row = (o = {}) => ({ id: "i1", sku: "MF-0001", name: "ZZ Sofa", model_no: "", category: "Sofas",
  vendor: "ZZ Vendor", vendor_code: "V1", qty: 2, cost: 10000, mrp: 20000, margin: 100, status: "In Stock",
  location: "Showroom", ...o });

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];

const mount = async (rows) => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/inventory" ? rows : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Inventory />); });
};

test("the model number is a column and can be searched", async () => {
  const rows = [row(), row({ id: "i2", sku: "MF-0002", name: "ZZ Chair", model_no: "AF-2203-C" })];
  await mount(rows);
  await act(async () => { $('[title="List"]').click(); });

  // The list view shows a Model No column, blank for an item that has none.
  const headers = $$("thead th").map((th) => th.textContent);
  expect(headers).toContain("Model No");
  const bodyRows = $$("tbody tr[data-testid], tbody tr").filter((tr) => tr.children.length > 2);
  expect(bodyRows[0].textContent).toContain("—");             // no model_no on the first row
  expect(bodyRows[1].textContent).toContain("AF-2203-C");

  // Typing a model number into the search box narrows the list to it.
  await act(async () => { $("[data-testid=inv-search]").dispatchEvent(new Event("focus")); });
  const box = $("[data-testid=inv-search]");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(box, "AF-2203");
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
  expect(document.body.textContent).toContain("ZZ Chair");
  expect(document.body.textContent).not.toContain("ZZ Sofa");
});

test("low stock: a count on the filters, a reorder note on the item, and the filter narrows the list", async () => {
  const rows = [row(), row({ id: "i2", sku: "MF-0002", name: "ZZ Chair" })];
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/inventory" ? rows
    : url === "/inventory/low-stock" ? { count: 1, out: 0, rows: [{ id: "i2", sku: "MF-0002", to_order: 6 }] } : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Inventory />); });
  await act(async () => {});
  expect($("[data-testid=inv-low-stock]").textContent).toContain("Low stock (1)");
  expect($("[data-testid=low-i2]").textContent).toContain("Reorder 6");
  expect($("[data-testid=low-i1]")).toBeNull();
  await act(async () => { $("[data-testid=inv-low-stock]").click(); });
  expect(document.body.textContent).toContain("ZZ Chair");
  expect(document.body.textContent).not.toContain("ZZ Sofa");
});

test("tick items and mark them sold out; the not-updated view narrows the list", async () => {
  const rows = [row(), row({ id: "i2", sku: "MF-0002", name: "ZZ Chair" })];
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/inventory" ? rows
    : url.startsWith("/inventory/not-updated") ? { days: 90, count: 1, rows: [{ id: "i2", sku: "MF-0002", days: 200 }] } : [] }));
  api.post.mockImplementation((url) => Promise.resolve({ data: url === "/inventory/sold-out/preview"
    ? { mark: [{ id: "i1", sku: "MF-0001", name: "ZZ Sofa", qty: 2 }], skip: [], units: 2, reasons: ["Sold earlier, not recorded"] }
    : { run_id: "r1", marked: [{ id: "i1" }], skipped: [] } }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Inventory />); });
  await act(async () => { $('[title="List"]').click(); });

  expect($("[data-testid=inv-bulk-bar]")).toBeNull();
  await act(async () => { $("[data-testid=select-i1]").click(); });
  expect($("[data-testid=inv-bulk-bar]").textContent).toContain("1 selected");
  await act(async () => { $("[data-testid=inv-bulk-sold-out]").click(); });
  await act(async () => {});
  expect(api.post).toHaveBeenCalledWith("/inventory/sold-out/preview", { ids: ["i1"] });
  expect($("[data-testid=sold-out-mark]").textContent).toContain("of 2 → 0, Sold");
  await act(async () => { $("[data-testid=sold-out-confirm]").click(); });
  expect(api.post).toHaveBeenCalledWith("/inventory/sold-out", { ids: ["i1"], quantities: {}, reason: "Sold earlier, not recorded", note: "" });

  // Not updated in 90+ days: only the item nobody has touched.
  const sel = $("[data-testid=inv-stale-filter]");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(sel, "90");
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await act(async () => {});
  expect(document.body.textContent).toContain("ZZ Chair");
  expect(document.body.textContent).not.toContain("ZZ Sofa");
});
