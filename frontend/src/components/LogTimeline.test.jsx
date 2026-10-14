import React, { act } from "react";
import { createRoot } from "react-dom/client";
import LogTimeline from "./LogTimeline";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { post: jest.fn() }, formatApiError: () => "" }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
const type = async (el, value) => { await act(async () => { Object.getOwnPropertyDescriptor(el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, "value").set.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
const addBtn = () => [...document.querySelectorAll("button")].find((b) => b.textContent.includes("Add entry"));
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const mount = async (onAppended = () => {}) => { const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(<LogTimeline entity="lead" itemId="L1" entries={[]} onAppended={onAppended} />); }); };

test("two clicks in the same instant save once, and the entry carries a request id", async () => {
  let release;
  api.post.mockImplementation(() => new Promise((r) => { release = () => r({ data: { log: [], follow_up_date: "2026-11-01" } }); }));
  await mount();
  await type(document.querySelector("textarea"), "Called, will revert");
  await act(async () => { addBtn().click(); addBtn().click(); });
  expect(api.post).toHaveBeenCalledTimes(1);
  expect(api.post.mock.calls[0][1].request_id).toBeTruthy();
  await act(async () => { release(); });
});

test("after a failure the text and date stay, and the retry reuses the same request id", async () => {
  api.post.mockRejectedValueOnce({ response: { data: { detail: "boom" } } }).mockResolvedValueOnce({ data: { log: [] } });
  await mount();
  await type(document.querySelector("textarea"), "Visit site");
  await type(document.querySelector('input[type="date"]'), "2026-11-05");
  await act(async () => { addBtn().click(); });
  expect(document.querySelector("textarea").value).toBe("Visit site");
  await act(async () => { addBtn().click(); });
  expect(api.post).toHaveBeenCalledTimes(2);
  expect(api.post.mock.calls[1][1].request_id).toBe(api.post.mock.calls[0][1].request_id);
  expect(api.post.mock.calls[1][1].next_follow_up).toBe("2026-11-05");
  expect(document.querySelector("textarea").value).toBe("");
});
