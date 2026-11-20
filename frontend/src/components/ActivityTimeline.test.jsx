import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ActivityTimeline from "./ActivityTimeline";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), patch: jest.fn() }, formatApiError: () => "" }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
let mockGrants = { calls: true, tasks: true };
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: (m) => !!mockGrants[m] }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const LEAD = { id: "L1", name: "ZZ Test", phone: "9000000011", customer_id: "C1", division: "Furniture" };
const FEED = {
  items: [
    { id: "wa-m1", type: "whatsapp", at: "2026-11-06T09:00:00", by: "", title: "WhatsApp from customer", text: "Is the sofa in stock?", meta: {} },
    { id: "call-c1", type: "call", at: "2026-11-04T12:00:00", by: "Rep", title: "Follow-up · Callback", text: "Call back Monday", meta: { duration_min: 3 } },
    { id: "stage-1", type: "stage", at: "2026-11-03T11:00:00", by: "Rep", title: "Stage: New → Contacted", text: "", meta: {} },
  ],
  upcoming: [{ id: "task-t1", type: "task", at: "", by: "Rep", title: "Send drawings", text: "", meta: { task_id: "t1", due_date: "2026-01-10", done: false } }],
  counts: { whatsapp: 1, call: 1, stage: 1, task: 1 },
};

let root;
const type = async (el, value) => { await act(async () => { Object.getOwnPropertyDescriptor(el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, "value").set.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
const button = (label) => [...document.querySelectorAll("button")].find((b) => b.textContent.includes(label));
const byId = (id) => document.querySelector(`[data-testid="${id}"]`);
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); mockGrants = { calls: true, tasks: true }; });
const mount = async (props = {}) => {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<ActivityTimeline entity="lead" record={LEAD} {...props} />); });
};
beforeEach(() => { api.get.mockResolvedValue({ data: FEED }); });

test("reads one feed and shows every kind of activity, open tasks apart and overdue", async () => {
  await mount();
  expect(api.get).toHaveBeenCalledWith("/activity/lead/L1", { skipCache: true });
  expect(byId("activity-wa-m1").textContent).toContain("Is the sofa in stock?");
  expect(byId("activity-call-c1").textContent).toContain("Follow-up · Callback");
  expect(byId("activity-upcoming").textContent).toContain("Overdue");
  await act(async () => { byId("activity-filter-call").click(); });
  expect(byId("activity-wa-m1")).toBeNull();
  expect(byId("activity-call-c1")).not.toBeNull();
});

test("Log a call posts to the call log with the record's phone and links, then reloads", async () => {
  api.post.mockResolvedValue({ data: {} });
  await mount();
  await act(async () => { byId("activity-action-call").click(); });
  await type(byId("activity-call-notes"), "Wants a quote by Friday");
  await act(async () => { byId("activity-call-save").click(); });
  const [url, body] = api.post.mock.calls[0];
  expect(url).toBe("/calls");
  expect(body).toMatchObject({ phone: "9000000011", customer_id: "C1", notes: "Wants a quote by Friday", outcome: "Interested" });
  expect(api.get).toHaveBeenCalledTimes(2);
});

test("New task is linked to the record", async () => {
  api.post.mockResolvedValue({ data: {} });
  await mount();
  await act(async () => { byId("activity-action-task").click(); });
  await type(byId("activity-task-title"), "Send drawings");
  await act(async () => { byId("activity-task-save").click(); });
  expect(api.post.mock.calls[0][0]).toBe("/tasks");
  expect(api.post.mock.calls[0][1]).toMatchObject({ title: "Send drawings", ref: "L1", ref_type: "lead" });
});

test("actions the Role does not allow are not offered", async () => {
  mockGrants = {};
  await mount();
  expect(byId("activity-action-call")).toBeNull();
  expect(byId("activity-action-task")).toBeNull();
  expect(byId("activity-tick-t1").disabled).toBe(true);
});

test("two clicks on a note in the same instant save once, with a request id", async () => {
  let release;
  api.post.mockImplementation(() => new Promise((r) => { release = () => r({ data: { log: [] } }); }));
  await mount();
  await type(document.querySelector("textarea"), "Called, will revert");
  await act(async () => { button("Add entry").click(); button("Add entry").click(); });
  expect(api.post).toHaveBeenCalledTimes(1);
  expect(api.post.mock.calls[0][1].request_id).toBeTruthy();
  await act(async () => { release(); });
});

test("after a failed note the text and date stay, and the retry reuses the same request id", async () => {
  const onLogAppended = jest.fn();
  api.post.mockRejectedValueOnce({ response: { data: { detail: "boom" } } }).mockResolvedValueOnce({ data: { log: [{ text: "Visit site" }] } });
  await mount({ onLogAppended });
  await type(document.querySelector("textarea"), "Visit site");
  await type(document.querySelector('[data-testid="activity-note"] input[type="date"]'), "2026-11-05");
  await act(async () => { button("Add entry").click(); });
  expect(document.querySelector("textarea").value).toBe("Visit site");
  await act(async () => { button("Add entry").click(); });
  expect(api.post).toHaveBeenCalledTimes(2);
  expect(api.post.mock.calls[1][1].request_id).toBe(api.post.mock.calls[0][1].request_id);
  expect(api.post.mock.calls[1][1].next_follow_up).toBe("2026-11-05");
  expect(document.querySelector("textarea").value).toBe("");
  expect(onLogAppended).toHaveBeenCalledWith([{ text: "Visit site" }], { log: [{ text: "Visit site" }] });
});
