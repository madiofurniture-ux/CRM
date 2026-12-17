import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StoreWalk from "./StoreWalk";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("react-router-dom", () => ({ Link: ({ children }) => <a>{children}</a> }));
jest.mock("sonner", () => { const toast = jest.fn(); toast.success = jest.fn(); toast.error = jest.fn(); return { toast }; });
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1" }, canDo: () => true }) }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisions: [] }) }));
jest.mock("@/components/CustomerProjectPicker", () => () => null);
jest.mock("@/lib/useStockCheck", () => ({ __esModule: true, default: () => [], toOrderNames: () => [], overStockMessage: () => "" }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
beforeEach(() => { jest.useFakeTimers(); localStorage.clear(); });
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); jest.useRealTimers(); });
const $ = (s) => document.querySelector(s);
const ITEM = { sku: "ZZ-1", name: "ZZ Chair", mrp: 1180, gst_pct: 18, qty: 5 };

test("a product can be reduced and removed from its card, and removed from the basket", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/inventory/lookup?") ? [ITEM] : {} }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<StoreWalk />); });
  await act(async () => { jest.advanceTimersByTime(300); });
  await act(async () => {});
  await act(async () => { $("[data-testid=walk-add-ZZ-1]").click(); });
  await act(async () => { $("[data-testid=walk-add-ZZ-1]").click(); });
  expect($("[data-testid=walk-stepper-ZZ-1]").textContent).toContain("2 added");
  await act(async () => { $("[data-testid=walk-less-ZZ-1]").click(); });
  expect($("[data-testid=walk-stepper-ZZ-1]").textContent).toContain("1 added");
  await act(async () => { $("[data-testid=walk-less-ZZ-1]").click(); });          // the last one: removed
  expect($("[data-testid=walk-stepper-ZZ-1]")).toBeNull();
  expect($("[data-testid=walk-basket-bar]").textContent).toContain("Tap products to add them");

  await act(async () => { $("[data-testid=walk-add-ZZ-1]").click(); $("[data-testid=walk-add-ZZ-1]").click(); });
  await act(async () => { $("[data-testid=walk-basket-bar]").click(); });
  expect($("[data-testid=walk-qty-ZZ-1]").textContent).toBe("2");
  await act(async () => { $("[data-testid=walk-remove-ZZ-1]").click(); });       // gone in one tap, whatever the qty
  expect($("[data-testid=walk-line-ZZ-1]")).toBeNull();
});
