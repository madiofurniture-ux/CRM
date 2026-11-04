import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ProductPicker from "./ProductPicker";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); jest.useRealTimers(); });
const $ = (sel) => document.querySelector(sel);

test("a row typed on by model number shows it, and picking it passes it through", async () => {
  jest.useFakeTimers();
  api.get.mockImplementation((url) => Promise.resolve({
    data: url.startsWith("/inventory/lookup")
      ? [{ sku: "MF-0002", name: "ZZ Chair", model_no: "AF-2203-C", category: "Chairs", mrp: 15000 }]
      : {},
  }));
  const onPick = jest.fn();
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<ProductPicker onPick={onPick} filters={false} />); });

  const input = $("[data-testid=product-picker-input]");
  await act(async () => {
    input.dispatchEvent(new Event("focus"));
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, "AF-2203");
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { jest.advanceTimersByTime(300); });
  await act(async () => { await Promise.resolve(); });

  expect(api.get).toHaveBeenCalledWith(expect.stringContaining("q=AF-2203"), { skipCache: true });
  const row = $("[data-testid=product-picker-opt-MF-0002]");
  expect(row.textContent).toContain("AF-2203-C");

  await act(async () => { row.click(); });
  expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ sku: "MF-0002", model_no: "AF-2203-C" }));
});

test("a division prop is sent along with the search, so a Furniture quote doesn't search D&W or MAP stock", async () => {
  jest.useFakeTimers();
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/inventory/lookup") ? [] : {} }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<ProductPicker onPick={jest.fn()} filters={false} division="Furniture" />); });

  const input = $("[data-testid=product-picker-input]");
  await act(async () => {
    input.dispatchEvent(new Event("focus"));
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, "chair");
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { jest.advanceTimersByTime(300); });
  await act(async () => { await Promise.resolve(); });

  expect(api.get).toHaveBeenCalledWith(expect.stringContaining("division=Furniture"), { skipCache: true });
});
