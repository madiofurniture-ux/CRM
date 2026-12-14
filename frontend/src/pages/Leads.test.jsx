import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Leads from "./Leads";
import api from "@/lib/api";

// New Lead asks for the architect once: picking them under Source Architect also makes them the Reference, and
// picking an architect as the Reference fills the Architect box (docs/VISITOR_TO_LEAD.md "Enter the architect once").
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({
  Link: ({ to, children }) => <a href={to}>{children}</a>, useNavigate: () => jest.fn(),
  useSearchParams: () => [new URLSearchParams(), jest.fn()],
}));
jest.mock("@/components/Topbar", () => ({ onAdd }) => (onAdd ? <button data-testid="topbar-add" onClick={onAdd}>add</button> : null));
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/components/ColumnFilters", () => () => null);
jest.mock("@/components/CsvImportModal", () => () => null);
jest.mock("@/components/RemarksTimeline", () => () => null);
jest.mock("@/components/CustomFieldInput", () => () => null);
jest.mock("@/components/ListViewPicker", () => () => null);
jest.mock("@/components/forms/FormDialog", () => () => null);
jest.mock("@/components/DivisionPicker", () => ({ __esModule: true, default: () => null, divisionsOf: (r) => r.divisions || [] }));
jest.mock("@/components/LostReasonDialog", () => ({ useWhyLost: () => (fn) => fn({}) }));
jest.mock("@/components/OpenLeadDialog", () => ({ useOpenLeadCheck: () => [(fn) => fn({}), null] }));
jest.mock("@/hooks/useWorkflow", () => ({ __esModule: true, default: () => ({ labels: ["New"], stages: [], stageOf: () => null,
  isKnownStage: () => true }), stageErrorMessage: () => "" }));
jest.mock("@/hooks/useColumnFilters", () => () => ({ apply: (r) => r, values: {}, active: [] }));
jest.mock("@/hooks/useCustomFields", () => () => ({ defs: [], fields: [] }));
jest.mock("@/hooks/useListViews", () => ({ __esModule: true,
  default: () => ({ views: [], current: { id: "all", filters: {} }, recentIds: [], markViewed: () => {}, select: () => {} }),
  viewIsDirty: () => false, recentRows: (r) => r }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisions: [], divisionLabel: "Division" }) }));
jest.mock("sonner", () => ({ toast: Object.assign(jest.fn(), { success: jest.fn(), error: jest.fn(), warning: jest.fn() }) }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "Desk", role: "admin" }, canDo: () => true }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const DATA = {
  "/leads": [], "/architects": [{ id: "ar1", name: "Kiran", type: "Architect" }], "/staff": [], "/users/directory": [],
  "/picklists": { lead_sources: { values: ["Walk-in", "Architect", "Google"] } },
};
let root;
beforeEach(() => {
  api.get.mockImplementation((url) => {
    if (url.startsWith("/leads/reference-options")) {
      return Promise.resolve({ data: [{ type: "architect", id: "ar1", name: "Kiran", detail: "Architect" }] });
    }
    return Promise.resolve({ data: DATA[url.split("?")[0]] ?? [] });
  });
});
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Leads />); });
  await act(async () => {});
  await act(async () => { $("[data-testid=topbar-add]").click(); });
};
const pickOption = async (testId, label) => {
  await act(async () => { $(`[data-testid=${testId}]`).click(); });
  const btn = [...$(`[data-testid=${testId}]`).parentElement.querySelectorAll("button")].find((b) => b.textContent.includes(label));
  await act(async () => { btn.click(); });
};

test("Source Architect + the architect fills the Reference", async () => {
  await mount();
  await pickOption("lf-source", "Architect");
  await pickOption("lf-architect", "Ar. Kiran");
  expect($("[data-testid=lf-reference]").value).toBe("Kiran");
  expect($("[data-testid=lf-reference-linked]").textContent).toBe("Architect");
  expect($("[data-testid=lf-reference-architect]")).not.toBeNull();
});

test("an architect picked as the Reference fills Source and the Architect box", async () => {
  jest.useFakeTimers();
  try {
    await mount();
    const input = $("[data-testid=lf-reference]");
    await act(async () => { input.focus(); input.dispatchEvent(new FocusEvent("focusin", { bubbles: true })); });
    await act(async () => { jest.advanceTimersByTime(300); });
    await act(async () => {});
    const opt = $("[data-testid=lf-reference-option]");
    await act(async () => { opt.dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); });
  } finally { jest.useRealTimers(); }
  expect($("[data-testid=lf-source]").textContent).toContain("Architect");
  expect($("[data-testid=lf-architect]").textContent).toContain("Ar. Kiran");
});
