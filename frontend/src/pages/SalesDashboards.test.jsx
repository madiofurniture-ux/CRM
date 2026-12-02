import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SalesDashboards from "./SalesDashboards";
import api from "@/lib/api";

jest.mock("@/components/home/DashboardTabs", () => ({ __esModule: true, default: () => <nav data-testid="dashboard-tabs" /> }));
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }), { virtual: true });
jest.mock("@/components/PageHeader", () => ({ __esModule: true, default: ({ title, actions }) => <div><h1>{title}</h1>{actions}</div> }));
jest.mock("@/components/SecondaryButton", () => ({ __esModule: true, default: ({ children, ...p }) => <button {...p}>{children}</button> }));
jest.mock("@/components/ErrorState", () => ({ __esModule: true, default: ({ title }) => <div>{title}</div> }));
jest.mock("@/components/StageBadge", () => ({ __esModule: true, default: ({ stage }) => <span>{stage}</span> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const chart = (group, title, slices) => ({ group, title, group_label: group, slices });
const DATA = {
  period: "month", divisions: ["Furniture", "MAP"], can_pick: true, people: ["ZZ Ravi"],
  objects: {
    leads: { label: "Leads", count: 3, value: 150, states: { open: 2, won: 1, lost: 0 }, charts: [
      chart("division", "Leads by division", [{ label: "Furniture", count: 2, value: 100 }, { label: "MAP", count: 1, value: 50 }]),
      chart("owner", "Leads by person handling", [{ label: "ZZ Ravi", count: 3, value: 150 }]),
      chart("stage", "Leads by status", [{ label: "New", count: 2, value: 100 }, { label: "Won", count: 1, value: 50 }])] },
    quotes: { label: "Quotations", count: 0, value: 0, states: { open: 0, won: 0, lost: 0 }, charts: [
      chart("division", "Quotations by division", [])] },
  },
};
const RECORDS = { object: "leads", count: 2, total: 100, rows: [{ id: "l1", name: "ZZ Latha", stage: "New", division: "Furniture" }] };

let root;
beforeEach(() => { try { window.localStorage.clear(); } catch { /* */ } });
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);

test("shows a donut per division / person / status, filters, and opens the records behind a slice", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/dashboard/charts/records") ? RECORDS : DATA }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<SalesDashboards />); });
  expect(api.get).toHaveBeenCalledWith("/dashboard/charts?period=month&state=all&who=all", { skipCache: true });
  expect($("[data-testid=dash-leads]").textContent).toContain("Leads by division");
  expect($("[data-testid=dash-leads] [data-testid=legend-division]").textContent).toContain("Furniture67%2");
  expect($("[data-testid=dash-quotes]").textContent).toContain("No records for these filters.");
  expect($("[data-testid=dash-visitors]")).toBeNull();                       // module not open to this person

  const division = $("[data-testid=dash-division]");
  await act(async () => { division.value = "MAP"; division.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(api.get).toHaveBeenLastCalledWith("/dashboard/charts?period=month&state=all&who=all&division=MAP", { skipCache: true });

  const furniture = $("[data-testid=dash-leads] [data-testid=legend-division] button");
  await act(async () => { furniture.click(); });
  expect(api.get).toHaveBeenLastCalledWith(
    "/dashboard/charts/records?period=month&state=all&who=all&division=MAP&object=leads&group=division&value=Furniture",
    { skipCache: true });
  const drill = $("[data-testid=chart-drill]");
  expect(drill.textContent).toContain("ZZ Latha");
  expect(drill.querySelector("a[href='/leads/l1']")).not.toBeNull();
});

jest.mock("recharts", () => {
  const Pass = ({ children }) => <div>{children}</div>;
  return { __esModule: true, ResponsiveContainer: Pass, PieChart: Pass, Pie: Pass, Cell: () => null, Tooltip: () => null,
    BarChart: Pass, Bar: () => null, XAxis: () => null, YAxis: () => null, CartesianGrid: () => null };
});

const SCORE = {
  ...DATA,
  visit_types: [{ key: "regular", label: "Regular walk-in" }, { key: "navaki", label: "Referred by Navaki" }],
  scorecard: {
    metrics: [
      { key: "walkins", label: "Walk-ins", object: "visitors", count: 12, value: 0, dated: true, before: 10, change: 20 },
      { key: "walkins_converted", label: "Walk-ins made leads", object: "visitors", count: 6, value: 0, dated: true, before: 3, change: 100, rate: 50 },
      { key: "followups_overdue", label: "Follow-ups overdue", object: "followups", count: 2, value: 0, dated: false, before: null, change: null },
    ],
    funnel: [{ key: "walkins", label: "Walk-ins", count: 12 }, { key: "walkins_converted", label: "Became leads", count: 6, rate: 50 }],
    trend: { series: ["visitors", "leads"], points: [{ label: "01 Dec", from: "2026-12-01", to: "2026-12-01", visitors: 3, leads: 1 }] },
    people: [{ name: "ZZ Sita", walkins: 7, converted: 4, rate: 57.1, leads: 3, leads_won: 1, quotes: 2, quote_value: 5000, won_value: 0, overdue: 1 },
      { name: "Unassigned", walkins: 5, converted: 2, rate: 40, leads: 0, leads_won: 0, quotes: 0, quote_value: 0, won_value: 0, overdue: 0 }],
  },
};
const FOLLOWUPS = { metric: "followups_overdue", object: "followups", count: 1, total: 0,
  rows: [{ id: "q9", kind: "quote", name: "ZZ Quote", number: "Q-9", stage: "Sent" }, { id: "v1", kind: "visitor", lead_id: "l7", name: "ZZ Walk", stage: "New" }] };

test("scorecard: metrics, scorecard cells and the visitor type filter open records and filter the dashboard", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/dashboard/charts/metric") ? FOLLOWUPS : SCORE }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<SalesDashboards />); });
  expect($("[data-testid=metric-walkins]").textContent).toContain("12");
  expect($("[data-testid=metric-walkins]").textContent).toContain("20% vs before");
  expect($("[data-testid=metric-walkins_converted]").textContent).toContain("50% of walk-ins");

  await act(async () => { $("[data-testid=metric-followups_overdue]").click(); });
  expect(api.get).toHaveBeenLastCalledWith("/dashboard/charts/metric?period=month&state=all&who=all&metric=followups_overdue", { skipCache: true });
  const drill = $("[data-testid=chart-drill]");
  expect(drill.querySelector("a[href='/quotes/q9']")).not.toBeNull();
  expect(drill.querySelector("a[href='/leads/l7']")).not.toBeNull();         // a walk-in opens the lead it became
  expect(drill.querySelector("a[href='/follow-ups']")).not.toBeNull();

  // A scorecard cell: that person's records; the drill can filter the whole dashboard to them.
  const sita = [...document.querySelectorAll("[data-testid=score-person]")].find((r) => r.textContent.includes("ZZ Sita"));
  const cell = [...sita.querySelectorAll("td button")].find((b) => b.textContent === "7");
  await act(async () => { cell.click(); });
  expect(api.get).toHaveBeenLastCalledWith("/dashboard/charts/metric?period=month&state=all&who=all&metric=walkins&person=ZZ+Sita", { skipCache: true });
  await act(async () => { $("[data-testid=drill-filter]").click(); });
  expect(api.get).toHaveBeenLastCalledWith("/dashboard/charts?period=month&state=all&who=ZZ+Sita", { skipCache: true });
  expect($("[data-testid=dash-chips]").textContent).toContain("ZZ Sita");

  const type = $("[data-testid=dash-type]");
  await act(async () => { type.value = "navaki"; type.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(api.get).toHaveBeenLastCalledWith("/dashboard/charts?period=month&state=all&who=ZZ+Sita&visit_type=navaki", { skipCache: true });
  expect($("[data-testid=dash-chips]").textContent).toContain("Referred by Navaki");
  await act(async () => { [...document.querySelectorAll("[data-testid=dash-chips] button")].find((b) => b.textContent === "Clear all").click(); });
  expect(api.get).toHaveBeenLastCalledWith("/dashboard/charts?period=month&state=all&who=all", { skipCache: true });
});

test("partner view: sales tiles, the division breakdown and its click-through", async () => {
  const PARTNER = { ...SCORE, partner: true, scorecard: { ...SCORE.scorecard,
    metrics: [...SCORE.scorecard.metrics, { key: "sales", label: "Sales booked", object: "sales", count: 3, value: 900000, collected: 400000, dated: true, before: 2, change: 50 }],
    divisions: [{ division: "MAP", walkins: 5, converted: 2, leads: 2, quotes: 1, quote_value: 100, won_value: 0, sales: 1, sales_value: 900000, collected: 400000, balance: 500000 }] } };
  const SALES = { metric: "sales_balance", object: "sales", count: 1, total: 500000, rows: [{ id: "s1", kind: "sale", number: "SO-1", name: "ZZ Buyer", stage: "Open", value: 500000 }] };
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/dashboard/charts/metric") ? SALES : PARTNER }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<SalesDashboards />); });
  expect($("[data-testid=partner-badge]")).not.toBeNull();
  expect($("[data-testid=metric-sales]").textContent).toContain("collected");
  const row = $("[data-testid=score-division]");
  const balance = [...row.querySelectorAll("td button")].pop();
  await act(async () => { balance.click(); });
  expect(api.get).toHaveBeenLastCalledWith("/dashboard/charts/metric?period=month&state=all&who=all&metric=sales_balance&division=MAP", { skipCache: true });
  expect($("[data-testid=chart-drill]").textContent).toContain("SO-1");
  expect($("[data-testid=chart-drill] a[href='/sales']")).not.toBeNull();
});
