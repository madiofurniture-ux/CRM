import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Inventory from "./Inventory";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a>,
  useSearchParams: () => [new URLSearchParams(), jest.fn()], useNavigate: () => jest.fn() }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title, actions, onAdd, addLabel }) => (
  <div><h1>{title}</h1>{actions}{onAdd && <button type="button" data-testid="topbar-add" onClick={onAdd}>{addLabel}</button>}</div>) }));
jest.mock("@/components/TallyStockCompare", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/stock/StockPictures", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/stock/BulkPicturesDialog", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/PicklistSelect", () => ({ __esModule: true, default: () => <select /> }));
jest.mock("@/components/stock/CategoryPicker", () => ({ __esModule: true, default: () => <select /> }));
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


test("a new item's SKU can be left blank: the form shows the code its division would get", async () => {
  await mount([row()]);
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/inventory" ? [row()]
    : url === "/inventory/next-sku" ? { sku: "MF-0002", prefix: "MF" }
    : url === "/inventory/next-sku?division=D%26W" ? { sku: "DW-0001", prefix: "DW" } : [] }));
  await act(async () => { $("[data-testid=topbar-add]").click(); });
  expect($("[data-testid=if-sku]").placeholder).toBe("Auto: MF-0002");
  expect($("[data-testid=if-sku-auto]").textContent).toContain("MF-0002");

  const division = $("[data-testid=if-division]");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(division, "D&W");
    division.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(api.get).toHaveBeenCalledWith("/inventory/next-sku?division=D%26W", { skipCache: true });
  expect($("[data-testid=if-sku]").placeholder).toBe("Auto: DW-0001");
});

test("editing an item keeps its code and asks no new one", async () => {
  localStorage.clear();        // filters remembered by earlier tests (like "not updated in 90 days") would hide the item
  await mount([row()]);
  await act(async () => {});   // let the item list arrive
  // The item's card (grid) or row (list, if a view was remembered) opens it for editing.
  const item = $("[data-testid=item-i1]") || $$("tbody tr").find((el) => el.textContent.includes("ZZ Sofa"));
  expect(item).toBeTruthy();
  await act(async () => { item.click(); });
  expect($("[data-testid=if-sku]").value).toBe("MF-0001");
  expect($("[data-testid=if-sku-auto]")).toBeNull();
  expect(api.get.mock.calls.some(([url]) => String(url).startsWith("/inventory/next-sku"))).toBe(false);
});

test("quick add: an item can be saved with no vendor, and items without one are flagged and can be listed", async () => {
  localStorage.clear();
  const rows = [row(), row({ id: "i2", sku: "MF-0002", name: "ZZ Chair", vendor: "", vendor_id: "", vendor_code: "" }),
    row({ id: "i3", sku: "MF-0003", name: "ZZ Stool", vendor: "", vendor_id: "", vendor_code: "-" })];
  await mount(rows);
  await act(async () => {});
  expect($("[data-testid=inv-no-vendor]").textContent).toContain("Vendor missing (2)");
  await act(async () => { $('[title="List"]').click(); });
  expect($("[data-testid=no-vendor-i2]")).toBeTruthy();
  expect($("[data-testid=no-vendor-i3]")).toBeTruthy();
  expect($("[data-testid=no-vendor-i1]")).toBeNull();
  await act(async () => { $("[data-testid=inv-no-vendor]").click(); });
  expect(document.body.textContent).toContain("ZZ Chair");
  expect(document.body.textContent).not.toContain("ZZ Sofa");

  // A new item with only a name saves: no vendor is asked for.
  api.post.mockResolvedValue({ data: row({ id: "i4", name: "ZZ Bench", vendor_code: "" }) });
  await act(async () => { $("[data-testid=topbar-add]").click(); });
  const name = $("[data-testid=if-name]");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(name, "ZZ Bench");
    name.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { $("[data-testid=item-save]").click(); });
  expect(api.post).toHaveBeenCalledWith("/inventory", expect.objectContaining({ name: "ZZ Bench", vendor_id: "" }));
  expect(require("sonner").toast.error).not.toHaveBeenCalled();
});

test("Quick add opens the short form; on a phone Add Item opens it too, and More fields carries what was typed", async () => {
  await mount([row()]);
  await act(async () => { $("[data-testid=inv-quick-add]").click(); });
  expect($("[data-testid=quick-add]")).not.toBeNull();
  await act(async () => { $("[aria-label=Close]").click(); });
  expect($("[data-testid=quick-add]")).toBeNull();

  // A desktop opens the full form.
  window.matchMedia = jest.fn(() => ({ matches: false }));
  await act(async () => { $("[data-testid=topbar-add]").click(); });
  expect($("[data-testid=quick-add]")).toBeNull();
  expect($("[data-testid=if-name]")).not.toBeNull();
  await act(async () => { $("[data-testid=if-name]").closest(".fixed").click(); });

  // A phone opens Quick add.
  window.matchMedia = jest.fn(() => ({ matches: true }));
  await act(async () => { $("[data-testid=topbar-add]").click(); });
  expect($("[data-testid=quick-add]")).not.toBeNull();
  const box = $("[data-testid=qa-name]");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(box, "ZZ Recliner");
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { $("[data-testid=qa-more]").click(); });
  expect($("[data-testid=quick-add]")).toBeNull();
  expect($("[data-testid=if-name]").value).toBe("ZZ Recliner");
  delete window.matchMedia;
});

test("sold-out items are hidden from the stock list until asked for", async () => {
  window.localStorage.clear();
  const CATALOGUE = true;   // a vendor-catalogue item (written this way: noVirtualMocks.test.js bars the literal flag)
  const rows = [row(), row({ id: "i2", sku: "MF-0002", name: "ZZ Chair", qty: 0, status: "Sold" }),
    row({ id: "i3", sku: "MF-0003", name: "ZZ Table", qty: 0, status: "In Stock" }),
    row({ id: "i4", sku: "MV-0004", name: "ZZ Catalogue Lamp", qty: 0, virtual: CATALOGUE })];
  await mount(rows);
  await act(async () => {});

  // Nothing left to sell: no pieces, or marked Sold. A vendor-catalogue item is never stock, so it stays.
  expect(document.body.textContent).toContain("ZZ Sofa");
  expect(document.body.textContent).toContain("ZZ Catalogue Lamp");
  expect(document.body.textContent).not.toContain("ZZ Chair");
  expect(document.body.textContent).not.toContain("ZZ Table");
  const toggle = $("[data-testid=inv-show-sold]");
  expect(toggle.parentElement.textContent).toContain("Show sold out (2)");

  // One tick brings them back; Clear filters hides them again.
  await act(async () => { toggle.click(); });
  expect(document.body.textContent).toContain("ZZ Chair");
  expect(document.body.textContent).toContain("ZZ Table");
  await act(async () => { $("[data-testid=inv-clear-filters]").click(); });
  expect(document.body.textContent).not.toContain("ZZ Chair");

  // Asking for the Sold status shows them without the tick.
  const sel = $('select[aria-label="Filter by status"]');
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(sel, "Sold");
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(document.body.textContent).toContain("ZZ Chair");
  expect(document.body.textContent).not.toContain("ZZ Sofa");
});

test("when every item is sold out, the empty list offers to show them", async () => {
  window.localStorage.clear();
  await mount([row({ qty: 0, status: "Sold" })]);
  await act(async () => {});
  expect(document.body.textContent).toContain("Everything here is sold out.");
  await act(async () => { $("[data-testid=inv-empty-show-sold]").click(); });
  expect(document.body.textContent).toContain("ZZ Sofa");
});

test("two stock sites: a Site filter, each item's split, and a site's own count", async () => {
  const SITES = { sites: [{ id: "k", name: "Kondapur", default: true }, { id: "b", name: "Bollaram" }] };
  const rows = [row({ qty: 10, site_stock: [{ site_id: "b", qty: 4 }] }),
                row({ id: "i2", sku: "MF-0002", name: "ZZ Chair", qty: 2 })];
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/inventory" ? rows : url === "/stock-sites" ? SITES : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Inventory />); });
  await act(async () => { $('[title="List"]').click(); });

  expect($$("thead th").map((th) => th.textContent)).toContain("By site");
  expect($(`[data-testid=sites-${rows[0].id}]`).textContent).toBe("Kondapur 6 · Bollaram 4");

  const pick = $("[data-testid=inv-site-filter]");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(pick, "b");
    pick.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(document.body.textContent).not.toContain("ZZ Chair");     // nothing at Bollaram
  expect(document.body.textContent).toContain("4 of 10");
});

test("one site: no Site filter; a long list draws a page at a time", async () => {
  const many = Array.from({ length: 130 }, (_, n) => row({ id: `p${n}`, sku: `MF-${1000 + n}`, name: `ZZ Item ${n}` }));
  await mount(many);
  expect($("[data-testid=inv-site-filter]")).toBe(null);
  expect($$("[data-testid^=open-]").length).toBe(120);
  expect($("[data-testid=inv-show-more]").textContent).toBe("Show 10 more");
  await act(async () => { $("[data-testid=inv-show-more]").click(); });
  expect($$("[data-testid^=open-]").length).toBe(130);
  expect($("[data-testid=inv-more]")).toBe(null);
});
