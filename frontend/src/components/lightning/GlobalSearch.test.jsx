import React, { act } from "react";
import { createRoot } from "react-dom/client";
import GlobalSearch from "./GlobalSearch";
import api from "@/lib/api";

const mockNav = jest.fn();
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("react-router-dom", () => ({ useNavigate: () => mockNav }));
jest.mock("@/lib/apps", () => ({ matchPages: () => [] }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
beforeEach(() => jest.useFakeTimers());
afterEach(() => {
  if (root) act(() => root.unmount());
  document.body.innerHTML = ""; root = undefined;
  jest.useRealTimers(); jest.clearAllMocks();
});

const type = async (value) => {
  const input = document.querySelector('[data-testid="global-search-input"]');
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(input, value); input.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { jest.advanceTimersByTime(300); });
  await act(async () => { await Promise.resolve(); });
};

const HITS = [
  { type: "sale", id: "so1", title: "SO-2612-041", subtitle: "ZZ Latha" },
  { type: "invoice", id: "in1", title: "MF/26-27/0101", subtitle: "ZZ Latha · Issued" },
  { type: "purchase_order", id: "po1", title: "PO-2612-007", subtitle: "V-014 · Ordered" },
  { type: "eway_bill", id: "in1", title: "331009876543", subtitle: "MF/26-27/0101", query: "331009876543" },
  { type: "inventory", id: "it9", title: "ZZ Sofa", subtitle: "SKU MF-1" },
];

test("orders, bills, POs and e-way bills open their own screens, a stock hit opens the item", async () => {
  api.get.mockResolvedValue({ data: HITS });
  const div = document.createElement("div"); document.body.appendChild(div);
  root = createRoot(div);
  await act(async () => root.render(<GlobalSearch />));
  const expected = ["/sales/so1", "/invoices?q=MF%2F26-27%2F0101", "/purchase-orders?q=PO-2612-007",
                    "/eway-bills?q=331009876543", "/inventory/it9"];
  for (let i = 0; i < HITS.length; i += 1) {
    await type("zz latha");
    const btn = document.querySelector(`[data-testid="search-result-${HITS[i].type}-${i}"]`);
    expect(btn).not.toBeNull();
    await act(async () => btn.click());
    expect(mockNav).toHaveBeenLastCalledWith(expected[i]);
  }
  expect(document.body.textContent).not.toContain("₹");
});

test("labels say what each hit is", async () => {
  api.get.mockResolvedValue({ data: HITS });
  const div = document.createElement("div"); document.body.appendChild(div);
  root = createRoot(div);
  await act(async () => root.render(<GlobalSearch />));
  await type("zz latha");
  const text = document.body.textContent;
  ["Sales order", "Invoice", "Purchase order", "E-way bill", "Stock"].forEach((l) => expect(text).toContain(l));
});
