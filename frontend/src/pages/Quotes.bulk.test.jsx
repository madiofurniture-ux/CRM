import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Quotes from "./Quotes";
import api from "@/lib/api";

// Bulk actions on Quotations (docs/BULK_ACTIONS.md): tick quotations, change owner or stage, confirm with the count.
// Won isn't offered: a won quotation is made one at a time with Convert to Sale.
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() } }));
jest.mock("react-router-dom", () => ({
  Link: ({ to, children }) => <a href={to}>{children}</a>, useSearchParams: () => [new URLSearchParams(), jest.fn()],
}));
jest.mock("@/components/Topbar", () => () => null);
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/components/ColumnFilters", () => () => null);
jest.mock("@/components/ColorKey", () => () => null);
jest.mock("@/components/WhatsAppButton", () => () => null);
jest.mock("@/components/StageBadge", () => ({ stage }) => <span>{stage}</span>);
jest.mock("@/components/ProductGallery", () => () => null);
jest.mock("@/components/ProductPicker", () => ({ __esModule: true, default: () => null, StockSplit: () => null, rateFromMrp: () => 0 }));
jest.mock("@/lib/useStockCheck", () => ({ __esModule: true, default: () => null, isSpecDivision: () => false, toOrderNames: () => [], overStockMessage: () => "" }));
jest.mock("@/components/LostReasonDialog", () => ({ useWhyLost: () => (fn) => fn({}) }));
jest.mock("@/hooks/useWorkflow", () => ({ __esModule: true, default: () => ({ labels: ["Quoted", "Negotiation", "Won", "Lost"],
  stageOf: (s) => ({ Quoted: { terminal: false }, Negotiation: { terminal: false }, Won: { terminal: true, won: true },
    Lost: { terminal: true, won: false } })[s] || null, isKnownStage: () => true }) }));
jest.mock("@/hooks/useColumnFilters", () => () => ({ apply: (r) => r, values: {}, active: [] }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisions: [] }) }));
jest.mock("@/components/PicklistSelect", () => ({ value, onChange, testId }) => (
  <select data-testid={testId} value={value} onChange={(e) => onChange(e.target.value)}>
    <option value="">-</option><option value="Price too high">Price too high</option>
  </select>
));
jest.mock("sonner", () => ({ toast: Object.assign(jest.fn(), { success: jest.fn(), error: jest.fn(), warning: jest.fn() }) }));
let mockCanEdit = true;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "Desk", role: "admin" },
  canDo: (m, a) => a !== "edit" || mockCanEdit, allowedDivisions: null }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const quote = (n) => ({ id: `Q${n}`, quote_no: `QT-${n}`, customer: `ZZ Customer ${n}`, division: "Furniture",
  stage: "Quoted", value: 100, date: "2026-12-01" });

let root;
beforeEach(() => {
  localStorage.clear();
  mockCanEdit = true;
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/quotes" ? [quote(1), quote(2), quote(3)]
    : url === "/staff" ? [{ id: "u2", name: "Kiran" }, { id: "u9", name: "Front Desk", shared_login: true },
      { id: "u8", name: "Gone", active: false }] : [] }));
  api.post.mockImplementation((url, body) => Promise.resolve({ data: {
    batch_id: "b1", action: body.action, done: body.ids.map((id) => ({ id, name: id })), skipped: [], held_messages: [] } }));
});
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Quotes />); });
  await act(async () => {});
};
const choose = async (sel, value) => {
  const el = $(sel);
  const setValue = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set;
  await act(async () => { setValue.call(el, value); el.dispatchEvent(new Event("change", { bubbles: true })); });
};
const click = async (sel) => { await act(async () => { $(sel).click(); }); await act(async () => {}); };

test("select every quotation shown and give them to someone else", async () => {
  await mount();
  await click("[data-testid=quote-select-page]");
  expect($("[data-testid=quote-bulk-count]").textContent).toBe("3 selected");
  expect($("[data-testid=quote-bulk-select-all]")).toBeNull();          // the list already holds every match
  await choose("[data-testid=quote-bulk-action]", "owner");
  await act(async () => {});
  // People only: not a shared front-desk login, not someone switched off.
  expect([...$("[data-testid=quote-bulk-owner]").options].map((o) => o.textContent)).toEqual(["Choose a person…", "Kiran"]);
  await choose("[data-testid=quote-bulk-owner]", "u2");
  await click("[data-testid=quote-bulk-apply]");
  expect($("[data-testid=quote-bulk-confirm]").textContent).toContain("Give 3 quotations to Kiran?");
  await click("[data-testid=quote-bulk-confirm-yes]");
  expect(api.post).toHaveBeenCalledWith("/quotes/bulk", { ids: ["Q1", "Q2", "Q3"], action: "owner", value: "u2" });
  expect($("[data-testid=quote-bulk-result-line]").textContent).toBe("3 changed");
});

test("Won isn't offered, and Lost asks for the reason", async () => {
  await mount();
  await click("[data-testid=quote-select-Q2]");
  await choose("[data-testid=quote-bulk-action]", "stage");
  const offered = [...$("[data-testid=quote-bulk-stage]").options].map((o) => o.value);
  expect(offered).toEqual(["", "Quoted", "Negotiation", "Lost"]);
  await choose("[data-testid=quote-bulk-stage]", "Lost");
  expect($("[data-testid=quote-bulk-apply]").disabled).toBe(true);
  await choose("[data-testid=quote-bulk-lost-reason]", "Price too high");
  await click("[data-testid=quote-bulk-apply]");
  expect($("[data-testid=quote-bulk-confirm]").textContent).toContain("Move 1 quotation to Lost (Price too high)?");
  await click("[data-testid=quote-bulk-confirm-yes]");
  expect(api.post.mock.calls[0][1]).toEqual({ ids: ["Q2"], action: "stage", value: { stage: "Lost", lost_reason: "Price too high" } });
});

test("no tick boxes without the Quotations edit grant", async () => {
  mockCanEdit = false;
  await mount();
  expect($("[data-testid=quote-select-page]")).toBeNull();
  expect($("[data-testid=quote-select-Q1]")).toBeNull();
});
