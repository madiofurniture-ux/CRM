import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import BusinessPulse from "./BusinessPulse";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
let mockAuth = null;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => mockAuth }));
jest.mock("@/components/home/DashboardTabs", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/home/DivisionMetrics", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/BrandLogo", () => ({ DivisionLogo: () => <span /> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const PULSE = {
  today: "2026-12-16", fy_start: "2026-04-01", division: "", cash_hidden: true,
  kpis: [
    { key: "booked_mtd", label: "Booked this month", value: 1000, format: "money", link: "/sales" },
    { key: "collected_mtd", label: "Collected this month", value: 250, format: "money", change: 10, link: "/payments" },
    { key: "receivables", label: "Still to collect", value: 1400, format: "money", link: "/outstanding" },
  ],
  trend: [], divisions: [], ageing: [], funnel: [], by_mode: [],
  top_owing: [{ id: "S1", order_no: "SO-1", customer: "Anita Rao", division: "Furniture", value: 1000, balance: 400, days: 12 }],
  recent_receipts: [{ id: "P1", sale_id: "S1", customer: "Anita Rao", division: "Furniture", date: "2026-12-10", amount: 250, mode: "UPI" }],
};

let root;
beforeEach(() => { try { window.localStorage.clear(); } catch { /* */ } api.get.mockResolvedValue({ data: PULSE }); });
afterEach(() => { if (root) act(() => root.unmount()); root = undefined; document.body.innerHTML = ""; });
const mount = async () => {
  const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h);
  await act(async () => { root.render(<MemoryRouter><BusinessPulse /></MemoryRouter>); });
};
const $ = (s) => document.querySelector(s);

test("tiles link only to pages the person can open, and say when cash is left out", async () => {
  mockAuth = { canAccess: (p) => p === "analytics" || p === "sales" };
  await mount();
  expect(api.get).toHaveBeenCalledWith("/analytics/pulse", { skipCache: true });
  expect($("[data-testid=pulse-kpi-booked_mtd]").tagName).toBe("A");
  expect($("[data-testid=pulse-kpi-collected_mtd]").tagName).toBe("DIV");
  expect($("[data-testid=pulse-kpi-receivables]").tagName).toBe("DIV");
  expect($("[data-testid=pulse-owing] a[href='/sales/S1']")).not.toBeNull();
  expect($("[data-testid=pulse-cash-hidden]")).not.toBeNull();
});

test("without access to sales orders, the owing list shows names but no links", async () => {
  mockAuth = { canAccess: (p) => p === "analytics" };
  await mount();
  expect($("[data-testid=pulse-kpi-booked_mtd]").tagName).toBe("DIV");
  expect($("[data-testid=pulse-owing]").textContent).toContain("Anita Rao");
  expect($("[data-testid=pulse-owing] a")).toBeNull();
  expect($("[data-testid=pulse-receipts] a")).toBeNull();
});
