import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SalesDashboard from "./SalesDashboard";
import api from "@/lib/api";

jest.mock("@/components/home/DashboardTabs", () => ({ __esModule: true, default: () => <nav data-testid="dashboard-tabs" /> }));
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }), { virtual: true });
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "s1", name: "ZZ Ravi" } }) }));
jest.mock("@/components/PageHeader", () => ({ __esModule: true, default: ({ title, actions }) => <div><h1>{title}</h1>{actions}</div> }));
jest.mock("@/components/MetricCard", () => ({ __esModule: true, default: ({ label, value, sub }) => <div data-testid="tile">{label}|{value}|{sub}</div> }));
jest.mock("@/components/SectionCard", () => ({ __esModule: true, default: ({ title, children }) => <section><h2>{title}</h2>{children}</section> }));
jest.mock("@/components/SecondaryButton", () => ({ __esModule: true, default: ({ children, ...p }) => <button {...p}>{children}</button> }));
jest.mock("@/components/ErrorState", () => ({ __esModule: true, default: ({ title }) => <div>{title}</div> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const DATA = {
  visits: { count: 4, to_lead: 2, change: 100 }, leads: { new: 3, open: 5, change: -25, by_stage: [{ stage: "New", count: 5 }] },
  quotes: { count: 2, value: 150000, won: 1, change: null, open: 1, open_value: 100000, by_stage: [{ stage: "Quoted", count: 1, value: 100000 }] },
  followups: { overdue: 1, today: 1, this_week: 0, items: [{ kind: "lead", id: "l1", name: "ZZ Late", days: -2, phone: "9000000101" }] },
  sales: { count: 1, value: 50000, collected: 20000, balance: 30000, change: 10, by_division: [] },
  funnel: [{ step: "Walk-ins", count: 4 }, { step: "Leads", count: 3 }, { step: "Quotations", count: 2 }, { step: "Orders", count: 1 }],
  conversion: { lead_to_quote: 66.7, quote_to_order: 50 }, trend: [{ month: "Nov 26", sales: 50000, quotes: 2 }],
  can_pick: true, people: ["ZZ Ravi", "ZZ Sita"],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);

test("shows the person's figures, follow-ups and lets a manager switch whose figures and the period", async () => {
  api.get.mockResolvedValue({ data: DATA });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<SalesDashboard />); });
  expect(api.get).toHaveBeenCalledWith("/dashboard/sales?period=month&who=me", { skipCache: true });
  const tiles = [...document.querySelectorAll("[data-testid=tile]")].map((t) => t.textContent);
  expect(tiles[0]).toContain("Walk-ins|4|2 became leads");
  expect(tiles[3]).toContain("Follow-ups due|2|1 late");
  expect($("[data-testid=sdash-followups]").textContent).toContain("ZZ Late");
  expect($("[data-testid=sdash-followups]").textContent).toContain("2 days late");
  const who = $("[data-testid=sdash-who]");
  await act(async () => { who.value = "ZZ Sita"; who.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(api.get).toHaveBeenLastCalledWith("/dashboard/sales?period=month&who=ZZ%20Sita", { skipCache: true });
  const per = $("[data-testid=sdash-period]");
  await act(async () => { per.value = "today"; per.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(api.get).toHaveBeenLastCalledWith("/dashboard/sales?period=today&who=ZZ%20Sita", { skipCache: true });
});
