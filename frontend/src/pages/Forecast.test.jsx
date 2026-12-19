import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Forecast, { monthLabel, share } from "./Forecast";
import api from "@/lib/api";

// Sales forecast (docs/FORECAST.md): months against targets, deals to update, and the targets dialog for admin/promoters.
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children }) => <a href={to}>{children}</a> }));
jest.mock("@/components/Topbar", () => ({ actions }) => <div>{actions}</div>);
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisions: [{ id: "d1", slug: "Furniture" }] }) }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), info: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const month = (m, extra = {}) => ({ month: m, won: 0, won_count: 0, commit: 0, best_case: 0, pipeline: 0, open_count: 0,
  weighted: 0, target: null, gap: null, attained_pct: null, ...extra });
const DATA = {
  months: [month("2026-12", { won: 300000, won_count: 2, commit: 200000, weighted: 450000, target: 500000, gap: 50000, attained_pct: 60 }),
           month("2027-01", { pipeline: 100000, weighted: 10000 })],
  totals: { won: 300000, commit: 200000, best_case: 0, pipeline: 100000, weighted: 460000, target: 500000 },
  attention: [{ id: "o9", name: "ZZ Rao", stage: "Quoted", owner: "Asha", value: 80000, primary_quote_id: "q9",
                reason: "Close date passed", expected_close: "2026-11-30" }],
  attention_value: 80000, owners: ["Asha", "Ravi"], can_set_targets: true,
};
let root;
beforeEach(() => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/forecast/targets")
    ? { targets: { "2026-12": { _all: 500000 } } } : DATA }));
  api.put.mockResolvedValue({ data: {} });
});
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Forecast />); });
  await act(async () => {});
};
const change = async (sel, value) => act(async () => {
  const el = $(sel);
  const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
  setter.call(el, value);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});

test("month labels and bar widths", () => {
  expect(monthLabel("2026-12")).toMatch(/Dec.*2026/);
  expect(share(50, 200)).toBe(25);
  expect(share(500, 200)).toBe(100);
  expect(share(10, 0)).toBe(0);
});

test("shows the months, this month's gap to target and the deals to update", async () => {
  await mount();
  expect(api.get).toHaveBeenCalledWith("/forecast?months=6", { skipCache: true });
  expect($("[data-testid=forecast-row-2026-12]")).not.toBeNull();
  expect($("[data-testid=forecast-row-2027-01]")).not.toBeNull();
  expect($("[data-testid=forecast-summary]").textContent).toMatch(/short/);
  expect($("[data-testid=forecast-attention-o9]").textContent).toMatch(/Close date passed/);
  expect($("[data-testid=forecast-attention-o9] a").getAttribute("href")).toBe("/quotes/q9");
});

test("filters ask the server again with division and owner", async () => {
  await mount();
  await change("[data-testid=forecast-division]", "Furniture");
  await act(async () => {});
  expect(api.get).toHaveBeenLastCalledWith("/forecast?months=6&division=Furniture", { skipCache: true });
  await change("[data-testid=forecast-owner]", "Ravi");
  await act(async () => {});
  expect(api.get).toHaveBeenLastCalledWith("/forecast?months=6&division=Furniture&owner=Ravi", { skipCache: true });
});

test("admin and promoters set targets, with lakh shorthand", async () => {
  await mount();
  await act(async () => { $("[data-testid=forecast-set-targets]").click(); });
  await act(async () => {});
  expect($("[data-testid=target-2026-12-_all]").value).toBe("500000");
  await change("[data-testid=target-2027-01-furniture]", "12L");
  await act(async () => { $("[data-testid=forecast-targets-save]").click(); });
  expect(api.put).toHaveBeenCalledWith("/forecast/targets", { targets: {
    "2026-12": { _all: 500000 }, "2027-01": { furniture: 1200000 } } });
});

test("no Targets button for people who can't set them", async () => {
  api.get.mockImplementation(() => Promise.resolve({ data: { ...DATA, can_set_targets: false } }));
  await mount();
  expect($("[data-testid=forecast-set-targets]")).toBeNull();
});
