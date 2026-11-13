import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StockCategoriesDialog from "./StockCategoriesDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const REVIEW = {
  total: 5, with_suggestion: 2, standard: ["Beds", "Chairs", "Sofas"], list: ["Milano"], list_customised: false, counts: [],
  rows: [
    { id: "i1", sku: "ZZ-1", name: "ZZ Sofa 3 seater", division: "Furniture", category: "", why: "no category", suggested: "Sofas" },
    { id: "i2", sku: "ZZ-2", name: "ZZ Accent chair", division: "Furniture", category: "Milano", why: "model name used as the category", suggested: "Chairs" },
    { id: "i3", sku: "ZZ-3", name: "ZZ-4471", division: "Furniture", category: "", why: "no category", suggested: "" },
  ],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);
const mount = async () => {
  api.get.mockResolvedValue({ data: REVIEW });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<StockCategoriesDialog onClose={jest.fn()} onDone={jest.fn()} />); });
};

test("items with a suggestion come ticked, and applying sends only those", async () => {
  await mount();
  expect($("[data-testid=stock-cats-row-ZZ-1]")).not.toBeNull();
  expect($("[data-testid=stock-cats-row-ZZ-3]")).toBeNull();                       // no suggestion: under "All"
  expect($("[data-testid=stock-cats-pick-ZZ-2]").value).toBe("Chairs");
  expect($("[data-testid=stock-cats-apply]").textContent).toBe("Change 2 items");
  api.post.mockResolvedValueOnce({ data: { changed: 2, categories: ["Chairs", "Sofas"], list: ["Beds", "Chairs", "Sofas"] } });
  await act(async () => { $("[data-testid=stock-cats-apply]").click(); });
  expect(api.post.mock.calls[0][0]).toBe("/inventory/categories/apply");
  expect(api.post.mock.calls[0][1]).toEqual({ changes: [{ id: "i1", category: "Sofas" }, { id: "i2", category: "Chairs" }] });
  expect($("[data-testid=stock-cats-done]").textContent).toContain("2 items moved into 2 categories");
});

test("an item with no suggestion can be set by hand, and a category can be added to the choices", async () => {
  await mount();
  await act(async () => { $("[data-testid=stock-cats-show-all]").click(); });
  const pick = $("[data-testid=stock-cats-pick-ZZ-3]");
  expect(pick.value).toBe("");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call($("[data-testid=stock-cats-new]"), "ZZ Odds");
    $("[data-testid=stock-cats-new]").dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { $("[data-testid=stock-cats-add]").click(); });
  expect([...pick.options].map((o) => o.value)).toContain("ZZ Odds");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(pick, "ZZ Odds");
    pick.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect($("[data-testid=stock-cats-apply]").textContent).toBe("Change 3 items");
});

test("the items with no category can all be given one category together", async () => {
  await mount();
  await act(async () => { $("[data-testid=stock-cats-show-none]").click(); });
  expect($("[data-testid=stock-cats-row-ZZ-2]")).toBeNull();                       // it has a category: not in this view
  expect($("[data-testid=stock-cats-row-ZZ-3]")).not.toBeNull();
  const bulk = $("[data-testid=stock-cats-bulk]");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(bulk, "Beds");
    bulk.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await act(async () => { $("[data-testid=stock-cats-bulk-set]").click(); });
  expect($("[data-testid=stock-cats-pick-ZZ-1]").value).toBe("Beds");
  expect($("[data-testid=stock-cats-pick-ZZ-3]").value).toBe("Beds");
  expect($("[data-testid=stock-cats-apply]").textContent).toBe("Change 3 items");
});

test("it opens on the items with no category when nothing has a suggestion", async () => {
  api.get.mockResolvedValue({ data: { ...REVIEW, with_suggestion: 0, uncategorised: 1, rows: [REVIEW.rows[2]] } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<StockCategoriesDialog onClose={jest.fn()} onDone={jest.fn()} />); });
  expect($("[data-testid=stock-cats-row-ZZ-3]")).not.toBeNull();
});
