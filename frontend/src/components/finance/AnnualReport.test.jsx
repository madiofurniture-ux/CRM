import React, { act } from "react";
import { createRoot } from "react-dom/client";
import api from "@/lib/api";
import AnnualReport, { annualCsv } from "./AnnualReport";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("@/components/BrandLogo", () => ({ CompanyLogo: () => <span>logo</span> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const cmp = (c, p) => ({ this_year: c, last_year: p, change: c === null || p === null ? null : c - p });
const REPORT = {
  fy: 2026, label: "FY 2026-27", prev_label: "FY 2025-26", to_date: true, division: "",
  start: "2026-04-01", end: "2026-12-12", prev_start: "2025-04-01", prev_end: "2025-12-12",
  statement: [
    { key: "revenue", label: "Sales (revenue)", kind: "income", this_year: 100000, last_year: 50000, change: 50000, change_pct: 100 },
    { key: "vendor_cost", label: "Vendor orders & POs", kind: "cost", this_year: 60000, last_year: 20000, change: 40000, change_pct: 200 },
    { key: "net_profit", label: "Net profit", kind: "total", this_year: 30000, last_year: 35000, change: -5000, change_pct: -14.3 },
  ],
  collected: { this_year: 45000, last_year: 50000, change: -5000 },
  by_division: [{ name: "Furniture", revenue: cmp(100000, 0), vendor_cost: cmp(60000, 0), expenses: cmp(0, 0), gross_margin: cmp(40000, 0) }],
  overheads_by_category: [{ name: "Rent", amount: cmp(10000, 0) }],
  months: [{ label: "Apr 2026", revenue: 0, vendor_cost: 0, project_expenses: 0, overheads: 0, salaries: 0, incentives: 0, net_profit: 0 }],
  years: [{ fy: 2026, label: "FY 2026-27" }, { fy: 2025, label: "FY 2025-26" }],
  masked: false,
};

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
const q = (id) => el.querySelector(`[data-testid=${id}]`);

test("shows this year against last year, with privacy mode on by default, and asks for another year", async () => {
  api.get.mockResolvedValue({ data: REPORT });
  await act(async () => root.render(<AnnualReport />));
  await flush();
  expect(api.get.mock.calls[0][0]).toBe("/finance/annual-report?mask_other=true");
  expect(q("annual-revenue").textContent).toMatch(/₹1,00,000.*₹50,000.*\+₹50,000.*\+100%/);
  expect(q("annual-net_profit").textContent).toMatch(/−₹5,000.*-14.3%/);
  expect(q("annual-collected").textContent).toMatch(/₹45,000/);
  expect(q("annual-periods").textContent).toMatch(/same dates a year earlier/);
  const select = q("annual-fy");
  await act(async () => {
    select.value = "2025";
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
  expect(api.get.mock.calls.at(-1)[0]).toBe("/finance/annual-report?mask_other=true&fy=2025");
});

test("hidden figures show as dots, and a refused report says why", async () => {
  api.get.mockResolvedValueOnce({ data: { ...REPORT, masked: true, overheads_by_category: [],
    statement: [{ key: "net_profit", label: "Net profit", kind: "total", this_year: null, last_year: null, change: null, change_pct: null }] } });
  await act(async () => root.render(<AnnualReport />));
  await flush();
  expect(q("annual-net_profit").textContent).toMatch(/••••.*••••/);
  expect(el.textContent).toMatch(/Hidden in privacy mode/);

  act(() => root.unmount());
  root = createRoot(el);
  api.get.mockRejectedValueOnce({ response: { status: 403, data: { detail: "Not allowed" } } });
  await act(async () => root.render(<AnnualReport />));
  await flush();
  expect(el.textContent).toMatch(/needs Cashbook view on all records/);
});

test("the CSV has the statement, divisions, overheads and months", () => {
  const csv = annualCsv(REPORT).split("\n");
  expect(csv[1]).toBe("Line,FY 2026-27 (2026-04-01 to 2026-12-12),FY 2025-26 (2025-04-01 to 2025-12-12),Change,Change %");
  expect(csv).toContain("Sales (revenue),100000,50000,50000,100");
  expect(csv).toContain("Collected from customers (with GST),45000,50000,-5000,");
  expect(csv).toContain("Furniture,100000,0,40000,0");
  expect(csv).toContain("Rent,10000,0,10000");
  expect(csv).toContain("Apr 2026,0,0,0,0,0,0,0");
});
