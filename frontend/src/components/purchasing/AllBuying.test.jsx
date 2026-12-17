import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import AllBuying from "./AllBuying";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
let mockAuth;
let mockHidden = true;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => mockAuth }));
jest.mock("@/context/PrivacyModeContext", () => ({ usePrivacyMode: () => ({ isOtherHidden: mockHidden }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; api.get.mockReset(); });
const $ = (sel) => document.querySelector(sel);
const POS = [{ id: "p1", po_no: "PO-1", date: "2026-12-10", status: "Issued", vendor_name: "Acme", grand_total: 1000 }];
const VOS = [{ id: "v1", order_code: "MO-1", order_date: "2026-12-12", status: "Confirmed", vendor_code: "VEN-4", final_total: 9000 }];
const RFQS = [{ id: "r1", rfq_no: "RFQ-1", date: "2026-12-11", status: "Sent", title: "Doors", responses: [] }];

async function mount({ vendorOrders = true, cash = false } = {}) {
  mockAuth = {
    canOpen: (item) => item.id === "purchase-orders" || (vendorOrders && ["manufacturer-orders", "procurement"].includes(item.id)),
    canAccess: () => false,
    hasSpecial: (k) => k === "view_cash" && cash,
  };
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/manufacturer-orders") ? VOS : RFQS }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<MemoryRouter><AllBuying pos={POS} /></MemoryRouter>); });
  await act(async () => {});
}

test("lists purchase orders, vendor orders and quote requests together", async () => {
  await mount();
  expect($("[data-testid=all-buying-po-p1]")).not.toBeNull();
  expect($("[data-testid=all-buying-vo-v1]")).not.toBeNull();
  expect($("[data-testid=all-buying-rfq-r1]")).not.toBeNull();
  expect(api.get).toHaveBeenCalledWith("/manufacturer-orders?mask_other=true", { skipCache: true });
  // Without cash access a vendor order's total stays hidden.
  expect($("[data-testid=all-buying-vo-v1]").textContent).not.toContain("9,000");
});

test("someone who can't open vendor orders sees only purchase orders", async () => {
  await mount({ vendorOrders: false });
  expect(api.get).not.toHaveBeenCalled();
  expect($("[data-testid=all-buying-vo-v1]")).toBeNull();
  expect($("[data-testid=all-buying-new-vo]")).toBeNull();
});

test("a promoter with the privacy switch off sees the vendor order total", async () => {
  mockHidden = false;
  await mount({ cash: true });
  mockHidden = true;
  expect(api.get).toHaveBeenCalledWith("/manufacturer-orders?mask_other=false", { skipCache: true });
  expect($("[data-testid=all-buying-vo-v1]").textContent).toContain("9,000");
});
