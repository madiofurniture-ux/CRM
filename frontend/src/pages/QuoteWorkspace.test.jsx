import React, { act } from "react";
import { createRoot } from "react-dom/client";
import QuoteWorkspace from "./QuoteWorkspace";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn(), delete: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("react-router-dom", () => ({
  Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a>,
  useParams: () => ({ id: "Q1" }),
  useNavigate: () => jest.fn(),
}));
let mockAuth = { user: { id: "u1", role: "admin" } };
jest.mock("@/context/AuthContext", () => ({ useAuth: () => mockAuth }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title, actions }) => <><h1>{title}</h1>{actions}</> }));
jest.mock("@/components/BrandLogo", () => ({ DivisionLogo: () => null }));
jest.mock("@/components/StageProgressBar", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/ApprovalBar", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/ActivityTimeline", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/AttachmentPanel", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/PdfPreviewModal", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/ProductGallery", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/quotes/VendorPricingBar", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/quotes/VendorEstimateDialog", () => ({ inRange: () => true }));
jest.mock("@/components/GstRateInput", () => ({ __esModule: true, default: () => <input /> }));
jest.mock("@/components/ProductPicker", () => ({
  __esModule: true,
  default: ({ testId }) => <input data-testid={testId} />,
  StockSplit: ({ testId }) => <span data-testid={testId}>In stock</span>,
  rateFromMrp: (m) => Number(m) || 0,
}));
jest.mock("@/lib/useStockCheck", () => ({ __esModule: true, default: (lines) => lines.map(() => null) }));
jest.mock("@/hooks/usePicklists", () => ({ __esModule: true, default: () => ({ values: () => [] }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const WS = {
  quote: { id: "Q1", quote_no: "AF-1", version: 1, customer: "ZZ Ravi", division: "Furniture", tax_pct: 18, derived_status: "Sent" },
  preset: { layout: "catalogue", spec_fields: [{ key: "colour", label: "Colour" }] },
  lines: [
    { id: "l1", description: "ZZ Carpets", model_no: "Carpets", sku: "MF-0505", qty: 1, rate: 61500, mrp: 82000, discount_pct: 25, amount: 61500, list_amount: 82000 },
    { id: "l2", description: "ZZ Lounge Chair", qty: 2, rate: 1000, amount: 2000 },
  ],
  totals: { value: 63500, discount: 0, tax_total: 11430, grand_total: 74930, before_tax: 63500 },
  subtotal: 63500,
  discounts: { over: [], limit: 45, saved: 20500, list_total: 84000 },
  cost_summary: { cost: 7219, margin: 1, margin_pct: 1, lines: 2, lines_costed: 1 },
  versions: [1],
};

let root;
const mount = async (phone, ws = WS) => {
  window.matchMedia = jest.fn().mockImplementation(() => ({ matches: phone, addEventListener: jest.fn(), removeEventListener: jest.fn() }));
  api.get.mockImplementation((url) => {
    if (url.startsWith("/quotes/Q1/workspace")) return Promise.resolve({ data: ws });
    if (url.startsWith("/inventory/lookup")) return Promise.resolve({ data: [{ sku: "MF-0505", cost: 7219, price_tiers: [] }] });
    return Promise.resolve({ data: {} });
  });
  const el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  await act(async () => { root.render(<QuoteWorkspace />); });
  await act(async () => {});
};
const $ = (id) => document.querySelector(`[data-testid="${id}"]`);
const click = (node) => act(async () => { node.dispatchEvent(new MouseEvent("click", { bubbles: true })); });

afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); localStorage.clear(); mockAuth = { user: { id: "u1", role: "admin" } }; });

test("phone: lines are compact rows that open one at a time into the editor", async () => {
  await mount(true);
  expect($("quote-card-l1").textContent).toContain("ZZ Carpets");
  expect($("quote-card-how-l1").textContent).toMatch(/1 × .*82,000 · −25%/);
  expect($("quote-card-editor-l1")).toBeNull();
  expect($("quote-line-model-l1")).toBeNull();              // model no. lives in the details, not on the row
  await click($("quote-card-toggle-l1"));
  expect($("quote-card-editor-l1")).not.toBeNull();
  expect($("quote-line-model-l1")).not.toBeNull();
  await click($("quote-card-toggle-l2"));
  expect($("quote-card-editor-l1")).toBeNull();
  expect($("quote-card-editor-l2")).not.toBeNull();
});

test("landing price and margin stay hidden until asked for, and the choice is remembered", async () => {
  await mount(true);
  await click($("quote-card-toggle-l1"));
  expect($("landing-l1")).toBeNull();
  expect($("quote-margin")).toBeNull();
  await click($("quote-show-cost"));
  expect($("landing-l1").textContent).toContain("7,219");
  expect($("quote-margin")).not.toBeNull();
  expect(localStorage.getItem("quote.showCost")).toBe("1");
});

test("desktop: details row opens from the line, totals are pinned", async () => {
  await mount(false);
  expect($("quote-row-l1")).not.toBeNull();
  expect($("quote-line-details-l1")).toBeNull();
  await click($("quote-line-more-l1"));
  expect($("quote-line-details-l1")).not.toBeNull();
  expect($("quote-sticky-total").textContent).toContain("74,930");
});

const SOLD = { ...WS, sale: { id: "S9", sale_no: "SO-9" } };
const fieldsIn = (id) => [...$(id).querySelectorAll("input, select, textarea, button")];

test("an open quotation keeps its lines editable and shows no amend button", async () => {
  await mount(false);
  expect($("quote-lines-fieldset").disabled).toBe(false);
  expect($("quote-add-line")).not.toBeNull();
  expect($("quote-lines-locked")).toBeNull();
  expect($("quote-header-amend")).toBeNull();
});

test("a converted quotation shows its lines read-only and sends the change to Amend order", async () => {
  mockAuth = { user: { id: "u1", role: "admin" }, canDo: () => true, hasSpecial: () => false };
  await mount(false, SOLD);
  expect($("quote-lines-fieldset").disabled).toBe(true);
  expect($("quote-totals-fieldset").disabled).toBe(true);
  // The line and totals fields sit inside the disabled fieldsets, so the browser disables every one of them.
  expect(fieldsIn("quote-lines-fieldset").length).toBeGreaterThan(0);
  expect($("quote-save-totals").closest("fieldset")).toBe($("quote-totals-fieldset"));
  expect($("quote-add-line")).toBeNull();                    // no way to add a line
  expect($("quote-product-picker")).toBeNull();
  expect($("quote-row-l1")).not.toBeNull();                  // ...but the lines still show
  expect($("quote-lines-locked").textContent).toContain("SO-9");
  expect($("quote-lines-amend").getAttribute("href")).toBe("/sales/S9?amend=1");
  expect($("quote-amend-order").getAttribute("href")).toBe("/sales/S9?amend=1");
  expect($("quote-header-amend")).not.toBeNull();
});

test("desktop: a converted quotation's line details still open, read-only", async () => {
  mockAuth = { user: { id: "u1", role: "admin" }, canDo: () => true, hasSpecial: () => false };
  await mount(false, SOLD);
  const more = $("quote-line-more-l1");
  // The toggle is not a form control, so the disabled lines fieldset doesn't switch it off.
  expect(more.matches("button, input, select, textarea")).toBe(false);
  expect(more.getAttribute("role")).toBe("button");
  await click(more);
  expect($("quote-line-details-l1")).not.toBeNull();
  expect($("quote-line-details-l1").closest("fieldset")).toBe($("quote-lines-fieldset"));   // its fields stay disabled
  await act(async () => { more.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); });
  expect($("quote-line-details-l1")).toBeNull();             // the keyboard closes it again
});

test("phone: a converted quotation's specification still opens, with its fields disabled", async () => {
  mockAuth = { user: { id: "u1", role: "admin" }, canDo: () => true, hasSpecial: () => false };
  await mount(true, SOLD);
  await click($("quote-card-toggle-l1"));
  const specs = $("quote-line-specs-l1");
  expect(specs.matches("button, input, select, textarea")).toBe(false);
  await click(specs);
  expect($("quote-line-spec-fields-l1")).not.toBeNull();
  expect($("quote-line-spec-fields-l1").closest("fieldset")).toBe($("quote-lines-fieldset"));
});

test("a Sales Manager (convert access) gets Amend order on a converted quotation", async () => {
  mockAuth = { user: { id: "u2", role: "staff", role_id: "r1" }, canDo: (m, a) => m === "sales" && a === "edit",
               hasSpecial: (k) => k === "convert_quotes" };
  await mount(true, SOLD);
  expect($("quote-lines-amend").getAttribute("href")).toBe("/sales/S9?amend=1");
  expect($("quote-reopen")).not.toBeNull();
});

test("someone who can't amend sees the lines read-only and who to ask, with no amend button", async () => {
  mockAuth = { user: { id: "u3", role: "staff", role_id: "r2" }, canDo: () => false, hasSpecial: () => false };
  await mount(false, SOLD);
  expect($("quote-lines-fieldset").disabled).toBe(true);
  expect($("quote-lines-amend")).toBeNull();
  expect($("quote-header-amend")).toBeNull();
  expect($("quote-amend-order")).toBeNull();
  expect($("quote-reopen")).toBeNull();
  expect($("quote-locked-note").textContent).toContain("ask an admin or a Sales Manager to amend order SO-9");
});
