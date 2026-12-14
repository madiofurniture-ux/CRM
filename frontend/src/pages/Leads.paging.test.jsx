import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Leads from "./Leads";
import api from "@/lib/api";

// Leads one page at a time (docs/LEADS_PAGING.md): the table reads GET /leads?page=…, shows the total, and moves page
// by page; the board reads each column's count and first cards, with Load more per column.
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({
  Link: ({ to, children, ...p }) => <a href={to} data-testid={p["data-testid"]}>{children}</a>, useNavigate: () => jest.fn(),
  useSearchParams: () => [new URLSearchParams(), jest.fn()],
}));
jest.mock("@/components/Topbar", () => ({ subtitle }) => <div data-testid="topbar-subtitle">{subtitle}</div>);
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/components/ColumnFilters", () => () => null);
jest.mock("@/components/CsvImportModal", () => () => null);
jest.mock("@/components/RemarksTimeline", () => () => null);
jest.mock("@/components/CustomFieldInput", () => () => null);
jest.mock("@/components/ListViewPicker", () => () => null);
jest.mock("@/components/forms/FormDialog", () => () => null);
jest.mock("@/components/WhatsAppButton", () => () => null);
jest.mock("@/components/DivisionPicker", () => ({ __esModule: true, default: () => null, divisionsOf: (r) => r.divisions || [] }));
jest.mock("@/components/LostReasonDialog", () => ({ useWhyLost: () => (fn) => fn({}) }));
jest.mock("@/components/OpenLeadDialog", () => ({ useOpenLeadCheck: () => [(fn) => fn({}), null] }));
jest.mock("@/hooks/useWorkflow", () => ({ __esModule: true, default: () => ({ labels: ["New", "Won"], stages: [],
  stageOf: () => null, isKnownStage: () => true, probabilityOf: () => null }), stageErrorMessage: () => "" }));
jest.mock("@/hooks/useColumnFilters", () => () => ({ apply: (r) => r, values: {}, active: [], setValues: () => {} }));
jest.mock("@/hooks/useCustomFields", () => () => ({ defs: [], fields: [] }));
jest.mock("@/hooks/useListViews", () => ({ __esModule: true,
  default: () => ({ views: [], current: { id: "all", scope: "all", filters: {} }, recentIds: [], markViewed: () => {},
    select: () => {}, applied: () => {} }),
  viewIsDirty: () => false }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisions: [], divisionLabel: "Division" }) }));
jest.mock("sonner", () => ({ toast: Object.assign(jest.fn(), { success: jest.fn(), error: jest.fn(), warning: jest.fn() }) }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "Desk", role: "admin" }, canDo: () => true }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const lead = (n, stage = "New") => ({ id: `L${n}`, name: `ZZ Lead ${n}`, phone: `90000000${n}`, stage, value: 100, date: "2026-12-01" });
const leadCalls = () => api.get.mock.calls.map(([u]) => u).filter((u) => u.startsWith("/leads?"));
const params = (u) => Object.fromEntries(new URLSearchParams(u.split("?")[1]));

let root;
beforeEach(() => {
  localStorage.clear();
  api.get.mockImplementation((url) => {
    if (url.startsWith("/leads?")) {
      const p = params(url);
      if (p.facets === "stage") {
        return Promise.resolve({ data: { rows: [], total: 25, value_total: 2500, stages: [{ stage: "New", count: 23, value: 2300 }, { stage: "Won", count: 2, value: 200 }] } });
      }
      if (p.stage === "New") {
        const start = (Number(p.page) - 1) * 20;
        return Promise.resolve({ data: { rows: Array.from({ length: Math.min(20, 23 - start) }, (_, i) => lead(start + i + 1)), total: 23 } });
      }
      if (p.stage === "Won") return Promise.resolve({ data: { rows: [lead(90, "Won"), lead(91, "Won")], total: 2 } });
      const start = (Number(p.page) - 1) * 50;
      return Promise.resolve({ data: { rows: Array.from({ length: Math.min(50, 120 - start) }, (_, i) => lead(start + i + 1)),
        total: 120, value_total: 12000, page: Number(p.page), size: 50 } });
    }
    return Promise.resolve({ data: url.startsWith("/leads/filter-options") ? { reference: ["Instagram"] } : [] });
  });
});
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Leads />); });
  await act(async () => {});
};

test("the table reads one page, shows the total, and moves page by page", async () => {
  await mount();
  expect(params(leadCalls()[0])).toEqual({ page: "1", size: "50" });
  expect($$("[data-testid^=lead-open-]")).toHaveLength(50);
  expect($("[data-testid=topbar-subtitle]").textContent).toContain("120 leads");
  expect($("[data-testid=leads-pager-label]").textContent).toBe("1–50 of 120");
  expect($("[data-testid=leads-page-prev]").disabled).toBe(true);
  await act(async () => { $("[data-testid=leads-page-next]").click(); });
  await act(async () => {});
  expect(params(leadCalls().at(-1)).page).toBe("2");
  await act(async () => { $("[data-testid=leads-page-next]").click(); });
  await act(async () => {});
  expect($("[data-testid=leads-pager-label]").textContent).toBe("101–120 of 120");
  expect($$("[data-testid^=lead-open-]")).toHaveLength(20);
  expect($("[data-testid=leads-page-next]").disabled).toBe(true);
});

test("the search box goes to the server and starts again at page 1", async () => {
  jest.useFakeTimers();
  try {
    await mount();
    await act(async () => { $("[data-testid=leads-page-next]").click(); });
    const box = $("[data-testid=leads-search]");
    const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    await act(async () => { setValue.call(box, "kavya"); box.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { jest.advanceTimersByTime(300); });
    await act(async () => {});
  } finally { jest.useRealTimers(); }
  const last = params(leadCalls().at(-1));
  expect(last.q).toBe("kavya");
  expect(last.page).toBe("1");
});

test("the board shows each column's full count and loads more cards on demand", async () => {
  localStorage.setItem("madio.filter.leads.boardView", "true");
  await mount();
  const calls = leadCalls().map(params);
  expect(calls.some((p) => p.facets === "stage" && p.size === "1")).toBe(true);
  expect(calls.some((p) => p.stage === "New" && p.size === "20" && p.page === "1")).toBe(true);
  expect($("[data-testid=lead-kanban-count-New]").textContent).toBe("23");
  expect($$("[data-testid^=lead-kanban-card-]")).toHaveLength(22);
  expect($("[data-testid=lead-kanban-more-Won]")).toBeNull();
  await act(async () => { $("[data-testid=lead-kanban-more-New]").click(); });
  await act(async () => {});
  expect(params(leadCalls().at(-1))).toMatchObject({ stage: "New", page: "2" });
  expect($$("[data-testid^=lead-kanban-card-]")).toHaveLength(25);
  expect($("[data-testid=lead-kanban-more-New]")).toBeNull();
});

test("a Load more page that arrives after the search changed is dropped, not mixed into the new board", async () => {
  localStorage.setItem("madio.filter.leads.boardView", "true");
  let release;
  const plain = api.get.getMockImplementation();
  api.get.mockImplementation((url) => {
    const p = url.startsWith("/leads?") ? params(url) : {};
    if (p.stage === "New" && p.page === "2" && !p.q) return new Promise((res) => { release = res; });
    return plain(url);
  });
  jest.useFakeTimers();
  try {
    await mount();
    await act(async () => { $("[data-testid=lead-kanban-more-New]").click(); });
    const box = $("[data-testid=leads-search]");
    const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    await act(async () => { setValue.call(box, "kavya"); box.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { jest.advanceTimersByTime(300); });
    await act(async () => {});
    expect(params(leadCalls().at(-1)).q).toBe("kavya");
    await act(async () => { release({ data: { rows: [lead(21), lead(22), lead(23)], total: 23 } }); });
    await act(async () => {});
  } finally { jest.useRealTimers(); }
  // The new search's board: its own first 20 New cards and 2 Won, none of the old search's page 2.
  expect($$("[data-testid^=lead-kanban-card-]")).toHaveLength(22);
  expect($("[data-testid=lead-kanban-card-L21]")).toBeNull();
});
