import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Calls from "./Calls";
import api from "@/lib/api";

// Log a call: a known number fills the person in and shows what the call will be linked to
// (docs/ANALYTICS_AND_CALLS.md "Calls on the deal").
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("@/components/Topbar", () => () => null);
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/components/ColumnFilters", () => () => null);
jest.mock("@/hooks/useColumnFilters", () => () => ({ apply: (r) => r }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: () => true }) }));
jest.mock("@/hooks/usePicklists", () => () => ({ values: () => [] }));
jest.mock("@/context/TenantConfigContext", () => ({
  useTenantConfig: () => ({ divisions: [{ id: "1", slug: "Furniture" }, { id: "2", slug: "MAP" }] }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const LOOKUP = {
  person: { name: "ZZ Known", location: "Kondapur", division: "MAP", divisions: ["MAP"], customer_id: "c1", code: "C-9001" },
  lead: { id: "l1", stage: "Qualified" }, quote: { id: "q1", quote_no: "AF-2611-911", stage: "Quoted" },
  visitor: { id: "v1", date: "2026-11-20" },
};
let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });

test("a known number fills name, area, division and shows the lead, quotation and walk-in it links to", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/calls/lookup") ? LOOKUP : [] }));
  api.post.mockResolvedValue({ data: { id: "x1", phone: "9000000041", lead_id: "l1" } });
  const div = document.createElement("div");
  document.body.appendChild(div);
  root = createRoot(div);
  await act(async () => { root.render(<Calls />); });

  jest.useFakeTimers();
  const phone = div.querySelector('[data-testid="call-phone"]');
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(phone, "90000 00041"); phone.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { jest.advanceTimersByTime(350); });
  jest.useRealTimers();
  await act(async () => { await Promise.resolve(); await Promise.resolve(); });

  expect(api.get).toHaveBeenCalledWith("/calls/lookup?phone=9000000041", { skipCache: true });
  expect(div.querySelector('[data-testid="call-name"]').value).toBe("ZZ Known");
  expect(div.querySelector('[aria-label="Company or area"]').value).toBe("Kondapur");
  expect(div.querySelector('[aria-label="Division"]').value).toBe("MAP");
  const strip = div.querySelector('[data-testid="call-who"]').textContent;
  expect(strip).toContain("C-9001");
  expect(strip).toContain("Lead · Qualified");
  expect(strip).toContain("AF-2611-911");
  expect(div.querySelector('[data-testid="call-who-visitor"]')).not.toBeNull();
});


test("quick notes fill the notes, the outcome suggests a follow-up and it is sent with the call", async () => {
  api.get.mockResolvedValue({ data: [] });
  api.post.mockResolvedValue({ data: { id: "x2", phone: "9000000061", follow_up_date: "2026-12-08", task_id: "t1" } });
  const div = document.createElement("div");
  document.body.appendChild(div);
  root = createRoot(div);
  await act(async () => { root.render(<Calls />); });
  const phone = div.querySelector('[data-testid="call-phone"]');
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(phone, "9000000061"); phone.dispatchEvent(new Event("input", { bubbles: true })); });

  const chips = [...div.querySelectorAll('[data-testid="call-quick-notes"] button')];
  await act(async () => { chips.find((b) => b.textContent.includes("Wants a quotation")).click(); });
  await act(async () => { chips.find((b) => b.textContent.includes("Budget discussed")).click(); });
  expect(div.querySelector('[data-testid="call-notes"]').value).toBe("Wants a quotation; Budget discussed");

  const outcome = [...div.querySelectorAll('[data-testid="call-outcomes"] button')].find((b) => b.textContent === "Callback");
  await act(async () => { outcome.click(); });
  const date = div.querySelector('[data-testid="call-follow-up-date"]').value;
  expect(date).not.toBe("");   // Callback suggests tomorrow
  await act(async () => { div.querySelector('[data-testid="call-save"]').click(); });
  expect(api.post).toHaveBeenCalledWith("/calls", expect.objectContaining({
    outcome: "Callback", follow_up_date: date, callback_date: date, notes: "Wants a quotation; Budget discussed" }));
  expect(api.post.mock.calls[0][1]).not.toHaveProperty("follow_up_set");
});
