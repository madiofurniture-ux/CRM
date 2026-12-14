import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ResponseChip from "./ResponseChip";
import { parseHolidays, toggleDay } from "./LeadResponseSettings";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() },
  formatApiError: () => "" }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const now = new Date("2026-12-15T06:00:00Z");
const lead = (mins, extra = {}) => ({ id: "L1", response_due_at: new Date(now.getTime() + mins * 60000).toISOString(), ...extra });

let root;
let host;
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; });
const show = (props) => act(() => { root.render(<ResponseChip now={now} {...props} />); });
const chip = () => host.querySelector('[data-testid="lead-response-L1"]');

test("shows how close the response time is", () => {
  show({ lead: lead(90) });
  expect(chip().textContent).toBe("Not contacted");
  expect(chip().dataset.state).toBe("waiting");
  show({ lead: lead(10) });
  expect(chip().textContent).toContain("due soon");
  show({ lead: lead(-10) });
  expect(chip().textContent).toContain("overdue");
  expect(chip().title).toContain("It was due by");
});

test("nothing once contacted, closed, or with no response time", () => {
  show({ lead: lead(-10, { first_contacted_at: "x" }) });
  expect(host.innerHTML).toBe("");
  show({ lead: lead(-10), closed: true });
  expect(host.innerHTML).toBe("");
  show({ lead: { id: "L1" } });
  expect(host.innerHTML).toBe("");
});

test("settings helpers", () => {
  expect(toggleDay([0, 1, 5], 1)).toEqual([0, 5]);
  expect(toggleDay([0, 5], 2)).toEqual([0, 2, 5]);
  expect(parseHolidays("2026-12-25, 2027-01-14  2027-01-26,")).toEqual(["2026-12-25", "2027-01-14", "2027-01-26"]);
});
