import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Visitors from "./Visitors";
import api from "@/lib/api";

// The architect is entered once on Log Visitor: picking them as the Reference moves Source to Architect, and a
// returning customer brings their last architect and location (docs/VISITOR_TO_LEAD.md "Enter the architect once").
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
let mockParams = "";
// Like the router, setting the params changes what the next render reads (else ?new=1 would reopen the form forever).
let mockParamSets = 0;   // a plain function: CRA resets jest.fn implementations before each test
const mockSetParams = (p) => { mockParamSets += 1; mockParams = p.toString(); };
jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn(), useSearchParams: () => [new URLSearchParams(mockParams), mockSetParams] }));
jest.mock("@/components/Topbar", () => ({ onAdd, addLabel }) => (onAdd ? <button data-testid="topbar-add" onClick={onAdd}>{addLabel}</button> : null));
jest.mock("@/components/guide/GuideProvider", () => ({ EmptyTip: () => null }));
jest.mock("@/components/ColumnFilters", () => () => null);
jest.mock("@/components/products/ProductModal", () => () => null);
jest.mock("@/components/products/ShortlistPanel", () => () => null);
jest.mock("@/components/RemarksEditor", () => ({ __esModule: true, default: () => null, toRemarksArray: (r) => r || [] }));
jest.mock("@/components/DivisionPicker", () => ({ __esModule: true, default: () => null, divisionsOf: (r) => r.divisions || [] }));
jest.mock("@/hooks/useWorkflow", () => ({ __esModule: true, default: () => ({ labels: ["New", "Qualified"], isKnownStage: () => true, stageOf: () => null }),
  stageErrorMessage: () => "" }));
jest.mock("@/hooks/useColumnFilters", () => () => ({ apply: (r) => r }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "Desk" }, canDo: () => true, canAccess: () => true }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const ARCHITECTS = [{ id: "ar1", name: "Kiran", type: "Architect", firm: "KD" }];
const DATA = {
  "/visitors": [], "/leads": [], "/architects": ARCHITECTS, "/staff": [{ id: "u1", name: "Desk" }],
  "/picklists": { lead_sources: { values: ["Walk-in", "Architect", "Google"] } },
};
let root;
beforeEach(() => {
  api.get.mockImplementation((url) => {
    if (url.startsWith("/customers/search")) {
      return Promise.resolve({ data: [{ id: "c9", name: "ZZ Latha Rao", phone: "9000000035",
        recent: { location: "Kondapur", architect_id: "ar1", architect_name: "Kiran" } }] });
    }
    return Promise.resolve({ data: DATA[url.split("?")[0]] ?? [] });
  });
});
afterEach(() => { mockParams = ""; mockParamSets = 0; if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Visitors />); });
  await act(async () => {});
  await act(async () => { $("[data-testid=topbar-add]").click(); });
};
const pickOption = async (testId, label) => {
  await act(async () => { $(`[data-testid=${testId}]`).click(); });
  const btn = [...$(`[data-testid=${testId}]`).parentElement.querySelectorAll("button")].find((b) => b.textContent.includes(label));
  await act(async () => { btn.click(); });
};

test("picking the architect as Reference moves Source to Architect, and back when it's taken off", async () => {
  await mount();
  expect($("[data-testid=vf-source]").textContent).toContain("Walk-in");
  // The architect picker shows once the visitor type needs an architect (docs/FOOTFALL.md, Visitor type).
  expect($("[data-testid=vf-ref]")).toBeNull();
  await act(async () => { $("[data-testid=vf-type-architect_referral]").click(); });
  await pickOption("vf-ref", "Ar. Kiran");
  expect($("[data-testid=vf-source]").textContent).toContain("Architect");
  // Clearing the architect (the x on the picker) puts the default back.
  const clear = $("[data-testid=vf-ref] svg");
  await act(async () => { clear.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  expect($("[data-testid=vf-source]").textContent).toContain("Walk-in");
});

test("a returning customer brings their last architect and location", async () => {
  jest.useFakeTimers();
  try {
    await mount();
    // The name search opens on request: the mobile number is the first way a returning customer is found.
    expect($("[data-testid=customer-resolver-input]")).toBeNull();
    await act(async () => { $("[data-testid=vf-find-by-name]").click(); });
    const input = $("[data-testid=customer-resolver-input]");
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    await act(async () => { setter.call(input, "Latha"); input.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { jest.advanceTimersByTime(400); });
    await act(async () => {});
    await act(async () => { $("[data-testid=customer-resolver-c9]").click(); });
  } finally { jest.useRealTimers(); }
  expect($("[data-testid=vf-location]").value).toBe("Kondapur");
  expect($("[data-testid=vf-ref]").textContent).toContain("Ar. Kiran");
  expect($("[data-testid=vf-source]").textContent).toContain("Architect");
  expect($("[data-testid=vf-ref-from-last]")).not.toBeNull();
});

test("Source Architect without the architect is not saved", async () => {
  await mount();
  await pickOption("vf-source", "Architect");
  const set = (sel, v) => {
    const el = $(sel);
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  };
  await act(async () => { set("[data-testid=vf-first-name]", "ZZ Ravi"); set("[data-testid=vf-location]", "Kondapur"); });
  await act(async () => { $("[data-testid=visitor-save]").click(); });
  expect(api.post).not.toHaveBeenCalledWith("/visitors", expect.anything());
  expect(require("sonner").toast.error).toHaveBeenCalledWith("Pick the architect in Reference (Architect)");
});

// docs/VISITOR_TO_LEAD.md "The chain": each converted walk-in shows its lead and quotations, each one a link.
test("a converted walk-in links to its lead and its quotations; the others offer Make lead", async () => {
  DATA["/visitors"] = [{ id: "v1", name: "Surya Prakash", phone: "9885162668", converted_lead_id: "l1", stage: "Qualified" },
                       { id: "v2", name: "Asha", phone: "9000000001", stage: "New" }];
  DATA["/visitor-links"] = { v1: { lead_id: "l1", lead: { id: "l1", name: "Surya Prakash", stage: "Quoted" },
                                   quotes: [{ id: "q1", quote_no: "AF-2612-240", stage: "Sent" }] } };
  try {
    await mount();
    expect($("[data-testid=visitor-lead-v1]").textContent).toContain("Quoted");
    expect($("[data-testid=visitor-quote-q1]").textContent).toContain("AF-2612-240");
    expect($("[data-testid=visitor-convert-v2]").textContent).toContain("Make lead");
    expect($("[data-testid=visitor-convert-v1]")).toBeNull();
    // One stage per walk-in: once it has a lead, the lead's stage counts (shown on the lead chip), not a second one here.
    expect($("[data-testid=visitor-stage-on-lead-v1]")).not.toBeNull();
    expect($("[data-testid=visitor-stage-on-lead-v2]")).toBeNull();
    // No Value column: the walk-in form never asks for one.
    expect([...document.querySelectorAll("th")].map((th) => th.textContent)).not.toContain("Value");
  } finally { DATA["/visitors"] = []; delete DATA["/visitor-links"]; }
});

test("Save & make lead saves the walk-in, makes its lead, and says why when it can't", async () => {
  await mount();
  const set = (sel, v) => {
    const el = $(sel);
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  };
  await act(async () => { set("[data-testid=vf-first-name]", "ZZ Ravi"); set("[data-testid=vf-location]", "Kondapur");
                          set("[data-testid=vf-phone]", "9000000077"); });
  api.post.mockImplementation((url) => (url === "/visitors" ? Promise.resolve({ data: { id: "v9", name: "ZZ Ravi" } })
    : Promise.reject({ response: { data: { detail: "Not permitted: create leads" } } })));
  await act(async () => { $("[data-testid=visitor-save-lead]").click(); });
  await act(async () => {});
  expect(api.post).toHaveBeenCalledWith("/visitors", expect.objectContaining({ name: "ZZ Ravi" }));
  expect(api.post).toHaveBeenCalledWith("/convert/visitor-to-lead/v9");
  expect(require("sonner").toast.error).toHaveBeenCalledWith("Not permitted: create leads");
});

// docs/UI_BASELINE.md "Visitors": the number comes first, and Source and Remarks fold under "More details" (no Stage:
// a new walk-in starts New and, once it has a lead, the lead's stage counts).
test("Log Visitor starts with the mobile number and folds the rarely changed fields away", async () => {
  await mount();
  const form = $("[data-testid=visitor-form]");
  const order = [...form.querySelectorAll("[data-testid=vf-phone], [data-testid=vf-first-name], [data-testid=vf-location], [data-testid=vf-req]")]
    .map((el) => el.dataset.testid);
  expect(order).toEqual(["vf-phone", "vf-first-name", "vf-location", "vf-req"]);
  const more = $("[data-testid=vf-more]");
  expect(more.open).toBe(false);
  expect(more.contains($("[data-testid=vf-source]"))).toBe(true);
  expect($("[data-testid=vf-stage]")).toBeNull();
  expect(more.querySelector("summary").textContent).toContain("Walk-in");
});

// docs/VISITOR_TO_LEAD.md "Visit date": a walk-in can be logged a day or more after the visit, so its date is editable.
describe("visit date", () => {
  const set = (sel, v) => {
    const el = $(sel);
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const fill = async () => {
    await act(async () => { set("[data-testid=vf-first-name]", "ZZ Ravi"); set("[data-testid=vf-location]", "Kondapur");
                            set("[data-testid=vf-phone]", "9000000077"); });
  };

  test("defaults to today and saves the day the visit happened", async () => {
    await mount();
    const { todayIST } = require("@/lib/format");
    expect($("[data-testid=vf-date]").value).toBe(todayIST());
    expect($("[data-testid=vf-date]").getAttribute("max")).toBe(todayIST());
    await fill();
    await act(async () => { set("[data-testid=vf-date]", "2026-12-01"); });
    api.post.mockResolvedValue({ data: { id: "v9" } });
    await act(async () => { $("[data-testid=visitor-save]").click(); });
    expect(api.post).toHaveBeenCalledWith("/visitors", expect.objectContaining({ date: "2026-12-01", name: "ZZ Ravi" }));
  });

  test("a date after today is not saved", async () => {
    await mount();
    await fill();
    await act(async () => { set("[data-testid=vf-date]", "2999-01-01"); });
    await act(async () => { $("[data-testid=visitor-save]").click(); });
    expect(api.post).not.toHaveBeenCalledWith("/visitors", expect.anything());
    expect(require("sonner").toast.error).toHaveBeenCalledWith("The visit date can't be after today");
  });

  test("editing a walk-in changes its date and shows when it was entered", async () => {
    DATA["/visitors"] = [{ id: "v1", date: "2026-12-09", created_at: "2026-12-10T06:00:00+00:00", name: "Asha Rao",
                           first_name: "Asha", surname: "Rao", phone: "9000000001", location: "Kondapur", stage: "New" }];
    try {
      const host = document.createElement("div");
      document.body.appendChild(host);
      root = createRoot(host);
      await act(async () => { root.render(<Visitors />); });
      await act(async () => {});
      await act(async () => { $("[data-testid=visitor-name-v1]").click(); });
      expect($("[data-testid=vf-date]").value).toBe("2026-12-09");
      expect($("[data-testid=vf-entered-on]").textContent).toContain("Entered on");
      await act(async () => { set("[data-testid=vf-date]", "2026-12-08"); });
      api.put.mockResolvedValue({ data: { id: "v1" } });
      await act(async () => { $("[data-testid=visitor-save]").click(); });
      expect(api.put).toHaveBeenCalledWith("/visitors/v1", expect.objectContaining({ date: "2026-12-08" }));
    } finally { DATA["/visitors"] = []; }
  });
});

// Male / Female is no longer asked (nothing else reads it); one switch says the visitor is a company.
test("a company switch replaces the Male / Female / Company chips", async () => {
  await mount();
  expect($("[data-testid=vf-ctype-male]")).toBeNull();
  expect($("[data-testid=vf-surname]")).not.toBeNull();
  await act(async () => { $("[data-testid=vf-company]").click(); });
  expect($("[data-testid=vf-surname]")).toBeNull();
  expect($("[data-testid=vf-name]")).not.toBeNull();
});

// Home's "Log Visitor" shortcut (docs/TODAY_PANEL.md "Log Visitor shortcut") lands on /visitors?new=1: the form is
// already open, attended by whoever is logging it, and the address is tidied so it doesn't open again.
test("/visitors?new=1 opens the Log Visitor form once", async () => {
  mockParams = "new=1";
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Visitors />); });
  await act(async () => {});
  expect($("[data-testid=vf-source]")).not.toBeNull();
  expect(mockParamSets).toBe(1);
  expect(mockParams).toBe("");
});
