import React, { act } from "react";
import { createRoot } from "react-dom/client";
import GoingColdPanel from "./GoingColdPanel";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() }, formatApiError: () => "" }));
// react-router-dom v7 doesn't load under this Jest setup; a plain anchor stands in for Link (as in QuotationPanel.test).
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
let mockUser = { role: "user" };
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: mockUser, canDo: () => true }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const row = (kind, id, owner, divisions, extra = {}) => ({
  kind, id, name: `ZZ ${id}`, ref: kind === "quote" ? `QT-${id}` : "", owner, division: divisions[0], divisions,
  stage: kind === "quote" ? "Quoted" : "Contacted", value: 1000, phone: "9000000011", customer_id: `C-${id}`,
  last_activity: "2026-10-01", last_what: "Created", idle_days: 22, bucket: "at_risk", next_follow_up: "",
  scheduled: false, follow_up_overdue: false, lead_id: "", next_action: `Do something about ${id}`, ...extra,
});
const step = (count, leads, quotes) => ({ count, leads, quotes, value: count * 1000 });
const DATA = {
  thresholds: { needs_attention: 3, going_cold: 7, at_risk: 14 },
  labels: { needs_attention: "Needs attention", going_cold: "Going cold", at_risk: "At risk" },
  rows: [row("lead", "L1", "Ravi", ["MAP"]), row("quote", "Q1", "Meena", ["D&W"], { bucket: "going_cold", idle_days: 9 })],
  counts: { total: 2, leads: 1, quotes: 1, value: 2000 },
  by_bucket: { needs_attention: step(0, 0, 0), going_cold: step(1, 0, 1), at_risk: step(1, 1, 0) },
  by_owner: [{ name: "Meena", count: 1, leads: 0, quotes: 1, value: 1000 }, { name: "Ravi", count: 1, leads: 1, quotes: 0, value: 1000 }],
  by_division: [{ name: "D&W", count: 1, leads: 0, quotes: 1, value: 1000 }, { name: "MAP", count: 1, leads: 1, quotes: 0, value: 1000 }],
  lost: { days: 90, leads: [{ name: "Price too high", count: 2, value: 5000, share: 100 }], quotes: [] },
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); mockUser = { role: "user" }; });
const coldCalls = () => api.get.mock.calls.filter(([u]) => u === "/followups/going-cold");
const mount = async (onCount = () => {}) => {
  api.get.mockImplementation((url) => Promise.resolve({
    data: url === "/followups/going-cold" ? DATA : { stages: [{ label: "Contacted" }, { label: "Qualified" }, { label: "Lost", terminal: true }] },
  }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<GoingColdPanel onCount={onCount} />); });
};
const $ = (sel) => document.querySelector(sel);
const button = (text) => [...document.querySelectorAll("button")].find((b) => b.textContent.startsWith(text));
const choose = async (sel, value) => {
  await act(async () => { $(sel).value = value; $(sel).dispatchEvent(new Event("change", { bubbles: true })); });
};
const type = async (el, value) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};

test("shows each deal with what to do next, the steps, filters and search", async () => {
  const onCount = jest.fn();
  await mount(onCount);
  expect(coldCalls()[0][1]).toEqual(expect.objectContaining({ params: { include_scheduled: false, include_expired: false } }));
  expect(onCount).toHaveBeenCalledWith(2);
  expect(api.get.mock.calls.filter(([u]) => u.startsWith("/workflows/")).length).toBe(2);   // once per workflow, not per card
  expect($("[data-testid=cold-step-at_risk]").textContent).toContain("At risk · 14+ days");
  const lead = $("[data-testid=cold-L1]");
  expect(lead.querySelector("a").getAttribute("href")).toBe("/leads?open=L1");
  expect([...lead.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toContain("/customers/C-L1");
  expect($("[data-testid=cold-next-L1]").textContent).toBe("Next: Do something about L1");
  expect($("[data-testid=cold-Q1] a").getAttribute("href")).toBe("/quotes/ws/Q1");
  expect($("[data-testid=cold-summary]").textContent).toContain("Price too high");

  await choose("[data-testid=cold-division]", "D&W");
  expect($("[data-testid=cold-L1]")).toBeNull();
  await choose("[data-testid=cold-division]", "");
  await choose("[data-testid=cold-kind]", "lead");
  expect($("[data-testid=cold-Q1]")).toBeNull();
  await choose("[data-testid=cold-kind]", "");
  await act(async () => { $("[data-testid=cold-step-going_cold]").click(); });
  expect($("[data-testid=cold-L1]")).toBeNull();
  await act(async () => { $("[data-testid=cold-step-going_cold]").click(); });
  await type($("[data-testid=cold-search]"), "nothing like this");
  expect(document.body.textContent).toContain("Nothing matches these filters");
  expect($("[data-testid=cold-steps-edit]")).toBeNull();                                  // only an admin changes the steps
});

test("booking a follow-up sets the date without writing to the timeline", async () => {
  api.put.mockResolvedValue({ data: {} });
  await mount();
  await act(async () => { $("[data-testid=cold-plan-L1-1]").click(); });
  expect(api.put).toHaveBeenCalledWith("/leads/L1", { follow_up_date: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/) });
  await act(async () => { $("[data-testid=cold-plan-Q1-7]").click(); });
  expect(api.put).toHaveBeenCalledWith("/quotes/Q1", { next_follow_up: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/) });
  expect(api.post).not.toHaveBeenCalled();
  expect(coldCalls().length).toBe(3);                                                       // reloads after each
});

test("logging a call goes on the timeline; a stage change goes through the normal save", async () => {
  api.post.mockResolvedValue({ data: {} });
  api.put.mockResolvedValue({ data: {} });
  await mount();
  await act(async () => { $("[data-testid=cold-log-L1]").click(); });
  const form = $("[data-testid=cold-logform-L1]");
  await act(async () => { form.querySelector("select").value = "1"; form.querySelector("select").dispatchEvent(new Event("change", { bubbles: true })); });
  await act(async () => { form.querySelector("button[type=submit]").click(); });
  const [url, body] = api.post.mock.calls[0];
  expect(url).toBe("/log/lead/L1");
  expect(body).toEqual(expect.objectContaining({ kind: "call", text: "Call, no answer" }));
  expect(body.next_follow_up).toBeUndefined();
  await choose("[data-testid=cold-stage-L1]", "Qualified");
  expect(api.put).toHaveBeenCalledWith("/leads/L1", { stage: "Qualified" });
});

test("an admin can change the steps", async () => {
  mockUser = { role: "admin" };
  api.put.mockResolvedValue({ data: {} });
  await mount();
  await act(async () => { $("[data-testid=cold-steps-edit]").click(); });
  await act(async () => { button("Save").click(); });
  expect(api.put).toHaveBeenCalledWith("/followups/going-cold/settings",
    { thresholds: { needs_attention: 3, going_cold: 7, at_risk: 14 } });
});
