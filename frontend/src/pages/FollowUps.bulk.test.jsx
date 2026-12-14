import React, { act } from "react";
import { createRoot } from "react-dom/client";
import FollowUps from "./FollowUps";
import api from "@/lib/api";

// Bulk actions on Follow-ups (docs/BULK_ACTIONS.md): the rows are leads, so the Leads bar runs here with the two
// actions a follow-up list needs, through POST /leads/bulk.
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn() } }));
jest.mock("react-router-dom", () => ({
  Link: ({ to, children }) => <a href={to}>{children}</a>, useSearchParams: () => [new URLSearchParams()],
}));
jest.mock("@/components/Topbar", () => () => null);
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/components/GoingColdPanel", () => () => null);
jest.mock("sonner", () => ({ toast: Object.assign(jest.fn(), { success: jest.fn(), error: jest.fn(), warning: jest.fn() }) }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: () => true }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const lead = (n) => ({ id: `L${n}`, name: `ZZ Lead ${n}`, stage: "New", follow_up_date: "2026-12-01" });
const SUMMARY = { overdue: [lead(1), lead(2), lead(3)], today: [], counts: { overdue: 3, today: 0, upcoming: 0 } };

let root;
beforeEach(() => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/followups/summary" ? SUMMARY
    : url === "/followups/going-cold" ? { counts: { total: 0 } } : url === "/staff" ? [{ id: "u2", name: "Kiran" }] : [] }));
  api.post.mockImplementation((url, body) => Promise.resolve({ data: {
    batch_id: "b1", action: body.action, done: body.ids.map((id) => ({ id, name: id })), skipped: [], held_messages: [] } }));
});
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<FollowUps />); });
  await act(async () => {});
};
const setField = async (sel, value, proto = HTMLSelectElement.prototype) => {
  const el = $(sel);
  const setValue = Object.getOwnPropertyDescriptor(proto, "value").set;
  await act(async () => { setValue.call(el, value); el.dispatchEvent(new Event(proto === HTMLSelectElement.prototype ? "change" : "input", { bubbles: true })); });
};
const click = async (sel) => { await act(async () => { $(sel).click(); }); await act(async () => {}); };

test("move the follow-up date of every overdue lead at once", async () => {
  await mount();
  await click("[data-testid=fu-select-page]");
  expect($("[data-testid=fu-bulk-count]").textContent).toBe("3 selected");
  const offered = [...$("[data-testid=fu-bulk-action]").options].map((o) => o.value);
  expect(offered).toEqual(["", "owner", "follow_up"]);
  await setField("[data-testid=fu-bulk-action]", "follow_up");
  await setField("[data-testid=lead-bulk-date]", "2026-12-20", HTMLInputElement.prototype);
  await click("[data-testid=fu-bulk-apply]");
  expect($("[data-testid=fu-bulk-confirm]").textContent).toContain("Set the follow-up date of 3 leads to 2026-12-20?");
  await click("[data-testid=fu-bulk-confirm-yes]");
  expect(api.post).toHaveBeenCalledWith("/leads/bulk", { ids: ["L1", "L2", "L3"], action: "follow_up", value: "2026-12-20" });
});
