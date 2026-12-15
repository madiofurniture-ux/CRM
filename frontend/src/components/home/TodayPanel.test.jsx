import React, { act } from "react";
import { createRoot } from "react-dom/client";
import api from "@/lib/api";
import TodayPanel from "./TodayPanel";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
let mockCanAccess = () => true;
jest.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ user: { id: "u1", name: "Jags T" }, canAccess: (p) => mockCanAccess(p), canCompanyWide: () => true }),
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

const DATA = {
  "/followups/summary": { counts: { overdue: 3, today: 2 } },
  "/followups/going-cold": { counts: { total: 4, value: 250000 } },
  "/approvals/count": { waiting: 1 },
  "/finance/receivables?basis=due": { invoices: [{ balance: 1000, days_overdue: 5 }, { balance: 500, days_overdue: 0 }] },
  "/inventory/low-stock": { count: 2, out: 0 },
};

let root, host;
const mount = async () => {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<TodayPanel />); });
};
afterEach(() => {
  if (root) act(() => root.unmount());
  host?.remove();
  root = undefined;
  mockCanAccess = () => true;
  api.get.mockReset();
});
const tile = (id) => host.querySelector(`[data-testid=today-${id}]`);

test("shows what needs the person today, each tile linking to its list", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: DATA[url] }));
  await mount();
  expect(tile("followups").textContent).toContain("5");
  expect(tile("followups").textContent).toContain("3 overdue, 2 today");
  expect(tile("followups").getAttribute("href")).toBe("/follow-ups?bucket=overdue");
  expect(tile("cold").getAttribute("href")).toBe("/follow-ups?bucket=going_cold");
  expect(tile("approvals").getAttribute("href")).toBe("/items-to-approve");
  expect(tile("payments").textContent).toContain("1 invoice past the due date");
  expect(tile("stock").getAttribute("href")).toBe("/inventory?low=1");
  expect(host.querySelector("[data-testid=today-needs]").textContent).toBe("4 need you");
});

test("hides a tile the person can't open, or whose source refuses", async () => {
  mockCanAccess = (p) => p !== "inventory";
  api.get.mockImplementation((url) => (url === "/approvals/count"
    ? Promise.reject(new Error("403")) : Promise.resolve({ data: DATA[url] })));
  await mount();
  expect(tile("stock")).toBeNull();
  expect(tile("approvals")).toBeNull();
  expect(tile("followups")).not.toBeNull();
  expect(api.get.mock.calls.map((c) => c[0])).not.toContain("/inventory/low-stock");
});

test("follow-ups open Today's list when nothing is overdue", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/followups/summary"
    ? { counts: { overdue: 0, today: 2 } } : DATA[url] }));
  await mount();
  expect(tile("followups").getAttribute("href")).toBe("/follow-ups?bucket=today");
});

test("draws nothing when the person has none of these screens", async () => {
  mockCanAccess = () => false;
  await mount();
  expect(host.querySelector("[data-testid=today-panel]")).toBeNull();
});
