import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DwPriceLists from "./DwPriceLists";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }), { virtual: true });
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), warning: jest.fn() } }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title }) => <h1>{title}</h1> }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: () => true, canSeeCost: true }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const SHEET = {
  vendor: { vendor_name: "ZZ Windows Pvt Ltd", gstin: "36ABCDE1234F1Z5", price_date: "2026-12-01", gst_pct: 18 },
  file_name: "zz.xlsx", template: "MADIO-DW-PRICES-1",
  vendor_match: { id: "v1", name: "ZZ Windows Pvt Ltd", code: "V-001", matched_by: "GSTIN" },
  summary: { rows: 2, ok: 1, errors: 1, warnings: 0 },
  rows: [
    { id: "a", row: 3, description: "2 Track Sliding", series: "Madio Domal 27", unit: "sft", rate: 650, errors: [], warnings: [] },
    { id: "b", row: 4, description: "Bad", unit: "", rate: null, errors: ["No rate"], warnings: [] },
  ],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);

test("a filled sheet is checked row by row, then loaded for the matched vendor in one click", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/vendors" ? [{ id: "v1", name: "ZZ Windows Pvt Ltd" }] : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<DwPriceLists />); });
  expect(document.body.textContent).toContain("No price lists yet");
  await act(async () => { $("[data-testid=dw-price-load]").click(); });
  api.post.mockResolvedValueOnce({ data: SHEET });
  const input = $("[data-testid=dw-price-input]");
  Object.defineProperty(input, "files", { value: [new File(["x"], "zz.xlsx")], configurable: true });
  await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
  expect($("[data-testid=dw-price-summary]").textContent).toContain("1 of 2 rows can be loaded");
  expect(document.body.textContent).toContain("✕ No rate");
  expect($("[data-testid=dw-price-vendor]").value).toBe("v1");
  api.post.mockResolvedValueOnce({ data: { id: "pl1", row_count: 1, vendor: "ZZ Windows Pvt Ltd" } });
  await act(async () => { $("[data-testid=dw-price-save]").click(); });
  expect(api.post).toHaveBeenLastCalledWith("/dw-price-lists", { vendor_id: "v1", price_list: SHEET });
});
