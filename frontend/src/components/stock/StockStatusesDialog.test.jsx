import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StockStatusesDialog from "./StockStatusesDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const REVIEW = {
  statuses: ["In Stock", "Display", "Sold", "Missing", "Reserved"], counts: {}, off_list: 4, recent_runs: [],
  rows: [
    { status: "Available", items: 2, suggested: "In Stock", sample: [{ id: "i1", sku: "ZZ-1" }, { id: "i2", sku: "ZZ-2" }] },
    { status: "Damaged", items: 1, suggested: "", sample: [{ id: "i3", sku: "ZZ-3" }] },
    { status: "", items: 1, suggested: "In Stock", sample: [{ id: "i4", sku: "ZZ-4" }] },
  ],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);
const mount = async (onDone = jest.fn()) => {
  api.get.mockResolvedValue({ data: REVIEW });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<StockStatusesDialog onClose={jest.fn()} onDone={onDone} />); });
};

test("words with a suggestion come ticked, a word with none waits for a pick, and the change can be undone", async () => {
  const onDone = jest.fn();
  await mount(onDone);
  expect($("[data-testid=stock-statuses-row-blank]").textContent).toContain("No status");
  expect($("[data-testid=stock-statuses-pick-Damaged]").value).toBe("");
  expect($("[data-testid=stock-statuses-apply]").textContent).toBe("Change 3 items");

  api.post.mockResolvedValueOnce({ data: { run_id: "r1", changed: 3, changes: [] } });
  await act(async () => { $("[data-testid=stock-statuses-apply]").click(); });
  expect(api.post.mock.calls[0][0]).toBe("/inventory/statuses/apply");
  expect(api.post.mock.calls[0][1]).toEqual({ changes: [
    { from_status: "Available", to_status: "In Stock" }, { from_status: "", to_status: "In Stock" }] });
  expect($("[data-testid=stock-statuses-done]").textContent).toContain("3 items now carry a status from the list");
  expect(onDone).toHaveBeenCalled();

  api.post.mockResolvedValueOnce({ data: { restored: 3, kept: 0 } });
  await act(async () => { $("[data-testid=stock-statuses-undo]").click(); });
  expect(api.post.mock.calls[1][0]).toBe("/inventory/statuses/undo/r1");
});

test("nothing off the list: says so and offers no change", async () => {
  api.get.mockResolvedValue({ data: { ...REVIEW, rows: [], off_list: 0 } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<StockStatusesDialog onClose={jest.fn()} />); });
  expect($("[data-testid=stock-statuses-none]")).not.toBeNull();
  expect($("[data-testid=stock-statuses-apply]")).toBeNull();
});
