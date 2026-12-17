import React, { act } from "react";
import { createRoot } from "react-dom/client";
import api from "@/lib/api";
import HomeOverview, { greeting, myDayRows, extraCards } from "./HomeOverview";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
jest.mock("@/hooks/usePersistedState", () => {
  const { useState } = require("react");
  return { __esModule: true, default: (_k, d) => useState(d) };
});
jest.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ user: { id: "u1", name: "Jags T" }, canAccess: () => true, canCompanyWide: () => true }),
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

test("greeting follows the hour", () => {
  expect(greeting(9)).toBe("Good morning");
  expect(greeting(14)).toBe("Good afternoon");
  expect(greeting(20)).toBe("Good evening");
});

test("my day lists calls, then open visits, then payments", () => {
  const rows = myDayRows(
    { overdue: [{ id: "l1", name: "Ravi", phone: "99", follow_up_date: "2026-12-15" }],
      today: [{ id: "l2", name: "Sita" }],
      overdue_payments: [{ project_id: "p1", customer: "Anil", project_no: "PRJ-1" }] },
    [{ id: "v1", type: "measurement", status: "Scheduled", scheduled_at: "2026-12-17T11:30:00" },
     { id: "v2", type: "install", status: "Done" }],
  );
  expect(rows.map((r) => r.kind)).toEqual(["call", "call", "visit", "payment"]);
  expect(rows[0]).toMatchObject({ late: true, to: "/leads/l1", phone: "99" });
  expect(rows[2].sub).toContain("11:30");
  expect(rows[3].to).toBe("/projects/p1");
});

test("approval and stock cards only when there is something", () => {
  expect(extraCards(0, {})).toEqual([]);
  const cards = extraCards(2, { count: 3, out: 1 });
  expect(cards.map((c) => c.id)).toEqual(["approvals", "stock"]);
  expect(cards[1].tone).toBe("negative");
});

test("renders the funnel, the money the server sent and the attention cards", async () => {
  const DATA = {
    "/home/overview": {
      funnel: { steps: [{ id: "leads", name: "Leads", value: 4, to: "/leads" }, { id: "quotes", name: "Quotations", value: 2, to: "/quotations" }],
                biggest_drop: { from: "Leads", to: "Quotations", from_value: 4, to_value: 2, share: 0.5 } },
      money: { booked: { value: 100000, last_month: 50000 } },
      attention: [{ id: "cold", tone: "attention", tag: "Going cold", title: "1 big quote quiet", action: "Call", to: "/follow-ups", items: [] }],
    },
    "/followups/summary": { overdue: [], today: [], overdue_payments: [] },
    "/approvals/count": { waiting: 0 },
    "/inventory/low-stock": { count: 0 },
  };
  api.get.mockImplementation((url) => Promise.resolve({ data: DATA[url.split("?")[0]] ?? [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(<HomeOverview />); });
  await act(async () => {});
  expect(host.querySelector("[data-testid=home-funnel]")).not.toBeNull();
  expect(host.querySelector("[data-testid=funnel-drop]")).not.toBeNull();
  expect(host.querySelector("[data-testid=money-booked]")).not.toBeNull();
  // Money the server held back stays off the screen.
  expect(host.querySelector("[data-testid=money-vendors]")).toBeNull();
  expect(host.querySelector("[data-testid=attention-cold]")).not.toBeNull();
  act(() => root.unmount());
  host.remove();
});
