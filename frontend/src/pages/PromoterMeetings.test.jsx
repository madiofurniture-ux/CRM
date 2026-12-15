import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PromoterMeetings from "./PromoterMeetings";
import api from "@/lib/api";
import { toast } from "sonner";

jest.mock("@/lib/api", () => ({
  __esModule: true,
  default: { get: jest.fn(), post: jest.fn(), patch: jest.fn(), delete: jest.fn() },
  formatApiError: (d) => String(d || ""),
}));
let mockParams = new URLSearchParams("id=M1");
const mockSetParams = jest.fn();
jest.mock("react-router-dom", () => ({ useSearchParams: () => [mockParams, mockSetParams] }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "j", name: "Jags", role: "admin" } }) }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title, actions }) => <><h1>{title}</h1>{actions}</> }));
jest.mock("sonner", () => ({ toast: { error: jest.fn(), success: jest.fn(), info: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const PEOPLE = [
  { user_id: "j", name: "Jags" }, { user_id: "r", name: "Raghu" },
  { user_id: "n", name: "Naveen" }, { user_id: "k", name: "Kiran" },
];
const draft = (over = {}) => ({
  id: "M1", title: "Promoters' weekly meeting, 15 Dec 2026", date: "2026-12-15", start_time: "", location: "",
  status: "Draft", version: 3,
  attendees: PEOPLE.map((p) => ({ ...p, present: true })),
  signoffs: [{ user_id: "r", name: "Raghu", version: 3 }],
  items: [{ id: "i1", kind: "note", text: "Showroom footfall is up", added_by: "Jags" }],
  waiting_on: ["j", "k", "n"], needed: 4, me: { user_id: "j", present: true, agreed: false },
  history: [], earlier_open_actions: [],
  ...over,
});

let root, el, meeting;
const mount = async (m) => {
  meeting = m;
  api.get.mockImplementation((url) => {
    if (url === "/promoter-meetings") return Promise.resolve({ data: [{ id: "M1", title: m.title, date: m.date, status: m.status, agreed: 1, needed: 4 }] });
    if (url === "/promoter-meetings/people") return Promise.resolve({ data: PEOPLE });
    return Promise.resolve({ data: meeting });
  });
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  await act(async () => { root.render(<PromoterMeetings />); });
};
const q = (id) => el.querySelector(`[data-testid='${id}']`);
const click = async (node) => { await act(async () => { node.click(); }); };
const type = async (node, value) => {
  const proto = node.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, "value").set.call(node, value);
    node.dispatchEvent(new Event(node.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
};

afterEach(() => {
  act(() => root.unmount());
  el.remove();
  jest.clearAllMocks();
  mockParams = new URLSearchParams("id=M1");
});

test("shows the meeting, who has agreed, and agreeing sends the version on screen", async () => {
  await mount(draft());
  expect(q("pm-row-M1")).not.toBeNull();
  expect(el.textContent).toContain("Agreement: 1 of 4");
  expect(el.textContent).toContain("Showroom footfall is up");
  api.post.mockResolvedValue({ data: draft({ signoffs: [{ user_id: "r" }, { user_id: "j" }], me: { user_id: "j", present: true, agreed: true } }) });
  await click(q("pm-agree"));
  expect(api.post).toHaveBeenCalledWith("/promoter-meetings/M1/agree", { version: 3 });
  expect(el.textContent).toContain("You agreed.");
  expect(q("pm-withdraw")).not.toBeNull();
});

test("adds a point to the minutes, and an action item needs an owner first", async () => {
  await mount(draft());
  await type(q("pm-add-note"), "Open a second store in Whitefield");
  api.post.mockResolvedValue({ data: draft() });
  await click(q("pm-add-note-btn"));
  expect(api.post).toHaveBeenCalledWith("/promoter-meetings/M1/items", { kind: "note", text: "Open a second store in Whitefield" });

  api.post.mockClear();
  await type(q("pm-add-action"), "Get three shop quotes");
  await click(q("pm-add-action-btn"));
  expect(api.post).not.toHaveBeenCalled();
  expect(toast.error).toHaveBeenCalledWith("Pick who will do it");

  await type(q("pm-add-owner"), "r");
  await type(q("pm-add-due"), "2026-12-22");
  await click(q("pm-add-action-btn"));
  expect(api.post).toHaveBeenCalledWith("/promoter-meetings/M1/items",
    { kind: "action", text: "Get three shop quotes", owner_id: "r", due_date: "2026-12-22" });
});

test("agreed minutes are locked: no editing, and reopening asks for a reason", async () => {
  await mount(draft({
    status: "Agreed", agreed_at: "2026-12-15T05:00:00Z",
    signoffs: PEOPLE.map((p) => ({ user_id: p.user_id })), me: { user_id: "j", present: true, agreed: true },
    items: [{ id: "a1", kind: "action", text: "Get three shop quotes", owner_id: "r", owner: "Raghu", due_date: "2026-12-22", task_status: "Pending", added_by: "Jags" }],
  }));
  expect(el.textContent).toContain("Agreed by everyone present");
  expect(q("pm-agree")).toBeNull();
  expect(q("pm-add-note")).toBeNull();
  expect(el.textContent).toContain("Task: Pending");
  api.post.mockResolvedValue({ data: meeting });
  await click(q("pm-done-a1"));
  expect(api.post).toHaveBeenCalledWith("/promoter-meetings/M1/items/a1/done", { done: true });
  api.post.mockClear();
  await click(q("pm-reopen"));
  expect(q("pm-reopen-confirm").disabled).toBe(true);
  await type(q("pm-reopen-reason"), "Raghu's due date was wrong");
  api.post.mockResolvedValue({ data: draft() });
  await click(q("pm-reopen-confirm"));
  expect(api.post).toHaveBeenCalledWith("/promoter-meetings/M1/reopen", { reason: "Raghu's due date was wrong" });
});

test("a topic shows the box for what came of it while the minutes are open", async () => {
  await mount(draft({ items: [{ id: "t1", kind: "topic", text: "Kondapur rent", state: "open", added_by: "Naveen" }] }));
  expect(q("pm-outcome-t1")).not.toBeNull();
  expect(q("pm-state-t1").value).toBe("open");
});
