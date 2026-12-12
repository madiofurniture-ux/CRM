import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SiteVisits from "./SiteVisits";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title }) => <h1>{title}</h1> }));
jest.mock("@/components/StaffPicker", () => ({ __esModule: true,
  default: ({ onChange, testId }) => <button data-testid={testId} onClick={() => onChange("ZZ Fitter", { id: "f1" })}>crew</button> }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const VISITS = [
  { id: "v2", visit_no: "VIS-2612-002", type: "install", scheduled_at: "2026-12-16T09:00", status: "Planned", project_id: "P1", project_no: "PRJ-1", crew_names: ["ZZ Fitter"] },
  { id: "v1", visit_no: "VIS-2612-001", type: "application", scheduled_at: "2026-12-15T10:30", status: "In progress", project_id: "P2", project_no: "PRJ-2", crew_names: [] },
];

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

test("lists visits by day, filters by crew and checks in", async () => {
  api.get.mockResolvedValue({ data: VISITS });
  api.post.mockResolvedValue({ data: {} });
  await act(async () => root.render(<SiteVisits />));
  await flush();
  expect(api.get.mock.calls[0][0]).toMatch(/^\/site-visits\?date_from=\d{4}-\d{2}-\d{2}&date_to=/);
  expect(el.querySelector("[data-testid=visits-day-2026-12-15]").textContent).toContain("Madio Architectural Plasters");
  expect(el.querySelectorAll("[data-testid=visit-row]")).toHaveLength(2);
  expect(el.querySelectorAll("[data-testid=visit-check-in]")).toHaveLength(1);   // only the Planned one
  await act(async () => el.querySelector("[data-testid=visits-crew]").click());
  await flush();
  expect(api.get.mock.calls.at(-1)[0]).toContain("crew=f1");
  await act(async () => el.querySelector("[data-testid=visit-check-in]").click());
  await flush();
  expect(api.post).toHaveBeenCalledWith("/site-visits/v2/check-in", {});
});

// A Done visit is listed on the day it actually happened, which can be changed when it was marked done later.
test("a done visit shows the day it happened and can be moved to another day", async () => {
  api.get.mockResolvedValue({ data: [
    { id: "v3", visit_no: "VIS-2612-003", type: "survey", scheduled_at: "2026-12-12T10:00", visit_day: "2026-12-10",
      visited_on: "2026-12-10", status: "Done", project_id: "P1", project_no: "PRJ-1", crew_names: [] },
    ...VISITS] });
  api.put.mockResolvedValue({ data: {} });
  await act(async () => root.render(<SiteVisits />));
  await flush();
  const days = [...el.querySelectorAll("section")].map((s) => s.dataset.testid);
  expect(days).toEqual(["visits-day-2026-12-10", "visits-day-2026-12-15", "visits-day-2026-12-16"]);
  const input = el.querySelector("[data-testid=visit-visited-on]");
  expect(input.value).toBe("2026-12-10");
  expect(el.querySelectorAll("[data-testid=visit-visited-on]")).toHaveLength(1);   // only the Done one
  expect(el.querySelector("[data-testid=visits-day-2026-12-10]").textContent).toContain("planned");
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(input, "2026-12-09"); input.dispatchEvent(new Event("input", { bubbles: true })); });
  await flush();
  expect(api.put).toHaveBeenCalledWith("/site-visits/v3", { visited_on: "2026-12-09" });
});
