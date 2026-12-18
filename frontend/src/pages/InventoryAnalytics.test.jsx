import React, { act } from "react";
import { createRoot } from "react-dom/client";
import api from "@/lib/api";
import InventoryAnalytics from "./InventoryAnalytics";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("@/components/Topbar", () => () => null);

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
afterEach(() => { act(() => root.unmount()); host.remove(); });
const mount = async (data) => {
  api.get.mockResolvedValue({ data: { total_items: 2, total_qty: 3, total_mrp: 90000, by_category: [], by_vendor: [], by_location: [], aging: [], top_items: [], ...data } });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<InventoryAnalytics />); });
};

test("someone without landing-price access gets no Cost Value tile, not a ₹0 one", async () => {
  await mount({ total_cost: null });
  expect(host.textContent).toContain("MRP Value");
  expect(host.textContent).not.toContain("Cost Value");
});

test("the admin and promoters see the Cost Value tile", async () => {
  await mount({ total_cost: 45000 });
  expect(host.textContent).toContain("Cost Value");
});
