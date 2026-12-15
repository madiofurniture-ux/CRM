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
  // The architect is asked once: the Reference box folds to one line saying it is the architect above.
  expect($("[data-testid=lf-reference]")).toBeNull();
  expect($("[data-testid=lf-reference-architect]")).not.toBeNull();
  // "Someone else referred them" opens it, already holding the architect.
  await act(async () => { $("[data-testid=lf-reference-other]").click(); });
  expect($("[data-testid=lf-reference]").value).toBe("Kiran");
  expect($("[data-testid=lf-reference-linked]").textContent).toBe("Architect");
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

test("New Lead starts with the phone: no separate customer search box, rarely used fields folded away", async () => {
  await mount();
  expect(document.body.textContent).not.toContain("Search Existing Customer");
  expect($("[data-testid=lf-phone]")).not.toBeNull();
  expect($("[data-testid=lf-find-by-name]")).not.toBeNull();
  const more = $("[data-testid=lf-more]");
  expect(more.open).toBe(false);
  for (const id of ["lf-whatsapp", "lf-email", "lf-address", "lf-map-link", "lf-date", "lf-attended-by", "lf-next-action"]) {
    expect(more.querySelector(`[data-testid=${id}]`)).not.toBeNull();
  }
  // One staff box up front: the Owner.
  expect(document.body.textContent).not.toContain("Assigned to (Staff)");
  expect($("[data-testid=lf-assigned]")).not.toBeNull();
});

test("a number already on a customer offers that customer", async () => {
  jest.useFakeTimers();
  api.get.mockImplementation((url) => {
    if (url.startsWith("/customers/search")) return Promise.resolve({ data: [{ id: "c1", name: "Ravi Kumar", phone: "9876543210", recent: {} }] });
    return Promise.resolve({ data: DATA[url.split("?")[0]] ?? [] });
  });
  try {
    await mount();
    const input = $("[data-testid=lf-phone]");
    const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    await act(async () => { set.call(input, "9876543210"); input.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { jest.advanceTimersByTime(400); });
    await act(async () => {});
  } finally { jest.useRealTimers(); }
  expect($("[data-testid=lf-phone-owner]").textContent).toContain("Ravi Kumar");
  await act(async () => { $("[data-testid=lf-phone-owner-use]").click(); });
  expect($("[data-testid=lf-first-name]").value).toBe("Ravi");
  expect($("[data-testid=lf-linked-customer]")).not.toBeNull();
});

test("Attended by keeps saving the person's user id, which the lists show by name", async () => {
  const prev = DATA["/users/directory"];
  DATA["/users/directory"] = [{ id: "u7", name: "Mitwa" }];
  try {
    await mount();
    const opts = [...$("[data-testid=lf-attended-by]").querySelectorAll("option")];
    expect(opts.find((o) => o.textContent === "Mitwa").value).toBe("u7");
    expect(opts[0].value).toBe("");
  } finally { DATA["/users/directory"] = prev; }
});
