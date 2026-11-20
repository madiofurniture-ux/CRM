import React, { act } from "react";
import { createRoot } from "react-dom/client";
import LeadPage from "./LeadPage";
import api from "@/lib/api";

const mockNavigate = jest.fn();
let mockSearch = new URLSearchParams();
const mockSetSearch = jest.fn((p) => { mockSearch = new URLSearchParams(p); });
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("react-router-dom", () => ({
  Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a>,
  useParams: () => ({ id: "L1" }),
  useNavigate: () => mockNavigate,
  useSearchParams: () => [mockSearch, mockSetSearch],
}), { virtual: true });
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "ZZ Rep" }, canDo: () => true }) }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisionLabel: "Division" }) }));
jest.mock("@/hooks/useWorkflow", () => ({
  __esModule: true,
  default: () => ({ stages: [], labels: [], stageOf: (s) => (s === "Lost" ? { terminal: true } : { terminal: false }) }),
  stageErrorMessage: () => "no",
}));
jest.mock("@/hooks/useCustomFields", () => ({ __esModule: true, default: () => ({ defs: [{ key: "budget", label: "Budget" }] }) }));
jest.mock("@/components/LostReasonDialog", () => ({ useWhyLost: () => (save) => save({}) }));
jest.mock("@/components/lightning/LightningShell", () => ({ ObjectTile: () => <span /> }));
jest.mock("@/components/guide/GuideProvider", () => ({ HelpButton: () => null }));
jest.mock("@/components/StagePath", () => ({ __esModule: true, default: ({ value, onChange }) => <button data-testid="path" onClick={() => onChange("Qualified")}>{value}</button> }));
jest.mock("@/components/ApprovalBar", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/LogTimeline", () => ({ __esModule: true, default: () => <div data-testid="log" /> }));
jest.mock("@/components/LinkedTasksPanel", () => ({ __esModule: true, default: ({ refId }) => <div data-testid="tasks">{refId}</div> }));
jest.mock("@/components/AttachmentPanel", () => ({ __esModule: true, default: () => <div data-testid="files" /> }));
jest.mock("@/components/products/ShortlistPanel", () => ({ __esModule: true, default: () => <div data-testid="shortlist" /> }));
jest.mock("@/components/ErrorState", () => ({ __esModule: true, default: ({ title }) => <div data-testid="err">{title}</div> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const CONTEXT = {
  lead: {
    id: "L1", lead_id: "LD-2611-001", name: "ZZ Ravi", location: "Kondapur", phone: "9876543210", stage: "New",
    division: "Furniture", divisions: ["Furniture", "MAP"], assigned_to: "ZZ Rep", value: 250000, source: "Walk-in",
    reference: "Showroom", follow_up_date: "2000-01-01", custom_fields: { budget: "5L" },
    remarks_history: [{ id: "r1", text: "Wants a sofa", author_name: "ZZ Rep", created_at: "2026-11-01T10:00:00Z" }],
  },
  customer: { id: "C1", public_id: "pub1", name: "ZZ Ravi", code: "C-7", phone: "9876543210" },
  records: {
    quotes: [{ id: "Q1", quote_no: "Q-1", date: "2026-11-02", grand_total: 50000 }],
    tasks: [{ id: "T1", title: "Call back", status: "Open" }],
  },
  totals: { quotes: 1, tasks: 1 },
  timeline: [{ id: "a1", entity: "lead", action: "create", at: "2026-11-01" }],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); mockSearch = new URLSearchParams(); });
const $ = (s) => document.querySelector(s);
async function mount() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<LeadPage />); });
}

test("shows the lead's highlights, path, tabs and related lists", async () => {
  api.get.mockResolvedValue({ data: CONTEXT });
  await mount();
  expect(api.get).toHaveBeenCalledWith("/leads/L1/context", { skipCache: true });
  expect($("[data-testid=lead-page-title]").textContent).toBe("ZZ Ravi - Kondapur");
  const hl = $("[data-testid=lead-page-highlights]").textContent;
  expect(hl).toContain("Furniture, MAP");
  expect(hl).toContain("ZZ Rep");
  expect($("[data-testid=lead-hl-followup]").textContent).toContain("overdue");
  expect($("[data-testid=lead-edit]").getAttribute("href")).toBe("/leads?edit=L1&back=1");
  // Activity is the first tab; the side column has the customer, quotations, tasks and files.
  expect($("[data-testid=lead-page-tab-activity]").getAttribute("aria-selected")).toBe("true");
  expect($("[data-testid=log]")).not.toBeNull();
  expect($("[data-testid=lead-side-customer] a").getAttribute("href")).toBe("/customers/pub1");
  expect($("[data-testid=lead-side-quotes]").textContent).toContain("Q-1");
  expect($("[data-testid=tasks]").textContent).toBe("L1");
  expect($("[data-testid=lead-page-tab-related]").textContent).toContain("2");     // quotes + tasks
});

test("Details shows every section and adds a remark through the lead's own save", async () => {
  mockSearch = new URLSearchParams("tab=details");
  api.get.mockResolvedValue({ data: CONTEXT });
  api.put.mockResolvedValue({ data: { remarks_history: [...CONTEXT.lead.remarks_history, { id: "r2", text: "Visited again", author_name: "ZZ Rep" }] } });
  await mount();
  const details = $("[data-testid=lead-details]").textContent;
  expect(details).toContain("Showroom");
  expect(details).toContain("Budget");
  expect(details).toContain("5L");
  const draft = $("[data-testid=lead-remark-draft]");
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(draft, "Visited again"); draft.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { $("[data-testid=lead-remark-add]").click(); });
  const [url, body] = api.put.mock.calls[0];
  expect(url).toBe("/leads/L1");
  expect(body.remarks_history.map((r) => r.text)).toEqual(["Wants a sofa", "Visited again"]);
  expect(body.remarks_history[1].author_name).toBeUndefined();          // the server stamps who wrote it
  expect($("[data-testid=lead-remark-list]").textContent).toContain("Visited again");
});

test("moving the stage on the Path saves it and a missing lead shows a way back", async () => {
  api.get.mockResolvedValue({ data: CONTEXT });
  api.put.mockResolvedValue({ data: { stage: "Qualified" } });
  await mount();
  await act(async () => { $("[data-testid=path]").click(); });
  expect(api.put).toHaveBeenCalledWith("/leads/L1", { stage: "Qualified" });
  expect($("[data-testid=path]").textContent).toBe("Qualified");

  act(() => root.unmount()); root = undefined; document.body.innerHTML = "";
  api.get.mockRejectedValue({ response: { status: 404 } });
  await mount();
  expect($("[data-testid=err]").textContent).toContain("doesn't exist");
  expect($("[data-testid=lead-page-error] a").getAttribute("href")).toBe("/leads");
});

test("two remarks added quickly both reach the server, the second on top of the first", async () => {
  mockSearch = new URLSearchParams("tab=details");
  api.get.mockResolvedValue({ data: CONTEXT });
  let release;
  api.put.mockImplementation((url, body) => new Promise((ok) => { release = () => ok({ data: { remarks_history: body.remarks_history } }); }));
  await mount();
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  const type = async (text) => {
    const draft = $("[data-testid=lead-remark-draft]");
    await act(async () => { setter.call(draft, text); draft.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { $("[data-testid=lead-remark-add]").click(); });
  };
  await type("First");
  await type("Second");                                   // typed while the first is still saving
  expect(api.put).toHaveBeenCalledTimes(1);
  await act(async () => { release(); });
  expect(api.put).toHaveBeenCalledTimes(2);
  await act(async () => { release(); });
  expect(api.put.mock.calls[1][1].remarks_history.map((r) => r.text)).toEqual(["Wants a sofa", "First", "Second"]);
});
