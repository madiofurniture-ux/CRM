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
