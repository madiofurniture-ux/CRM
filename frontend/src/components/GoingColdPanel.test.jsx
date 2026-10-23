import React, { act } from "react";
import { createRoot } from "react-dom/client";
import GoingColdPanel from "./GoingColdPanel";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() }, formatApiError: () => "" }));
// react-router-dom v7 doesn't load under this Jest setup; a plain anchor stands in for Link (as in QuotationPanel.test).
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const row = (kind, id, owner, division, extra = {}) => ({
  kind, id, name: `ZZ ${id}`, ref: kind === "quote" ? `QT-${id}` : "", owner, division, divisions: [division], stage: "Quoted",
  value: 1000, phone: "9000000011", last_activity: "2026-10-01", last_what: "Created", idle_days: 22, follow_up: "",
  follow_up_overdue: false, expired: false, lead_id: "", ...extra,
});
const DATA = {
  days: 14,
  rows: [row("lead", "L1", "Ravi", "MAP"), row("quote", "Q1", "Meena", "D&W", { expired: true })],
  counts: { total: 2, leads: 1, quotes: 1, value: 2000 },
  by_owner: [{ name: "Meena", count: 1, value: 1000 }, { name: "Ravi", count: 1, value: 1000 }],
  by_division: [{ name: "D&W", count: 1, value: 1000 }, { name: "MAP", count: 1, value: 1000 }],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const mount = async (onCount = () => {}) => {
  api.get.mockResolvedValue({ data: DATA });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<GoingColdPanel onCount={onCount} />); });
};
const button = (text) => [...document.querySelectorAll("button")].find((b) => b.textContent.startsWith(text));

test("lists cold deals with links, and filters by owner and division", async () => {
  const onCount = jest.fn();
  await mount(onCount);
  expect(api.get).toHaveBeenCalledWith("/followups/going-cold", expect.objectContaining({ params: { days: 14 } }));
  expect(onCount).toHaveBeenCalledWith(2);
  expect(document.querySelector("[data-testid=cold-L1] a").getAttribute("href")).toBe("/leads?open=L1");
  expect(document.querySelector("[data-testid=cold-Q1] a").getAttribute("href")).toBe("/quotes/ws/Q1");
  expect(document.querySelector("[data-testid=cold-Q1]").textContent).toContain("offer expired");
  await act(async () => { button("Ravi").click(); });
  expect(document.querySelector("[data-testid=cold-Q1]")).toBeNull();
  await act(async () => { button("Ravi").click(); button("D&W").click(); });
  expect(document.querySelector("[data-testid=cold-L1]")).toBeNull();
  expect(document.querySelector("[data-testid=cold-Q1]")).toBeTruthy();
});

test("booking a follow-up sets a lead's date and goes on a quotation's timeline", async () => {
  api.put.mockResolvedValue({ data: {} });
  api.post.mockResolvedValue({ data: {} });
  await mount();
  await act(async () => { document.querySelector("[data-testid=cold-plan-L1-1]").click(); });
  expect(api.put).toHaveBeenCalledWith("/leads/L1", { follow_up_date: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/) });
  await act(async () => { document.querySelector("[data-testid=cold-plan-Q1-7]").click(); });
  const [url, body] = api.post.mock.calls[0];
  expect(url).toBe("/log/quote/Q1");
  expect(body.next_follow_up).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  expect(body.request_id).toBe(`cold-Q1-${body.next_follow_up}`);
  expect(api.get).toHaveBeenCalledTimes(3);              // the list reloads after each booking
});
