import React, { act } from "react";
import { createRoot } from "react-dom/client";
import QuotePage from "./QuotePage";
import api from "@/lib/api";

const mockNavigate = jest.fn();
let mockSearch = new URLSearchParams();
const mockSetSearch = jest.fn((p) => { mockSearch = new URLSearchParams(p); });
let mockUser = { id: "u1", name: "ZZ Rep", role: "user" };
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("react-router-dom", () => ({
  Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a>,
  useParams: () => ({ id: "Q1" }),
  useNavigate: () => mockNavigate,
  useSearchParams: () => [mockSearch, mockSetSearch],
}));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: mockUser, canDo: () => true }) }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisionLabel: "Division" }) }));
jest.mock("@/hooks/useWorkflow", () => ({
  __esModule: true,
  default: () => ({ stages: [], labels: [], stageOf: () => ({ terminal: false }) }),
  stageErrorMessage: () => "no",
}));
jest.mock("@/components/LostReasonDialog", () => ({ useWhyLost: () => (save) => save({}) }));
jest.mock("@/components/lightning/LightningShell", () => ({ ObjectTile: () => <span /> }));
jest.mock("@/components/guide/GuideProvider", () => ({ HelpButton: () => null }));
jest.mock("@/components/StagePath", () => ({ __esModule: true, default: ({ value, onChange }) => <button data-testid="path" onClick={() => onChange("Won")}>{value}</button> }));
jest.mock("@/components/ApprovalBar", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/record/ReferralShareCard", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/ActivityTimeline", () => ({ __esModule: true, default: ({ record }) => <div data-testid="log">{record.id}</div> }));
jest.mock("@/components/AttachmentPanel", () => ({ __esModule: true, default: () => <div data-testid="files" /> }));
jest.mock("@/components/PdfPreviewModal", () => ({ __esModule: true, default: ({ path }) => <div data-testid="pdf">{path}</div> }));
jest.mock("@/components/ErrorState", () => ({ __esModule: true, default: ({ title }) => <div data-testid="err">{title}</div> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const CONTEXT = {
  quote: { id: "Q1", quote_no: "AF-1", display_no: "AF-1 /1", version: 2, customer: "ZZ Ravi", customer_id: "C1", phone: "9000000001",
           division: "Furniture", stage: "Negotiation", derived_status: "Negotiation", by_user: "ZZ Rep", valid_until: "2000-01-01",
           expired: true, tax_pct: 18, approval: "pending" },
  lines: [
    { id: "l1", group: "Living", description: "ZZ Sofa", sku: "SF-1", qty: 1, rate: 45000, amount: 45000 },
    { id: "l2", group: "Dining", description: "ZZ Table", qty: 1, rate: 12000, amount: 12000 },
  ],
  totals: { subtotal: 57000, discount: 0, tax_total: 10260, grand_total: 67260, transport: 0 },
  discounts: { saved: 0 },
  customer: { id: "C1", public_id: "pub1", name: "ZZ Ravi", code: "C-7" },
  records: {
    leads: [{ id: "L1", name: "ZZ Ravi", stage: "Quoted" }],
    sales: [{ id: "S1", sale_no: "SO-1", value: 67260, paid: 20000 }],
  },
  sale: { id: "S1", sale_no: "SO-1" },
  deal: { quoted: 67260, ordered: 67260, received: 20000, balance: 47260 },
  version_list: [
    { version: 2, lines: 2, lines_total: 57000, started_at: "2026-11-05", current: true },
    { version: 1, lines: 2, lines_total: 54000, started_at: "2026-11-01", current: false },
  ],
  timeline: [],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); mockSearch = new URLSearchParams(); mockUser = { id: "u1", name: "ZZ Rep", role: "user" }; });
const $ = (s) => document.querySelector(s);
async function mount() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<QuotePage />); });
}

test("shows the quotation's highlights, lines, deal money and connected records", async () => {
  api.get.mockResolvedValue({ data: CONTEXT });
  await mount();
  expect(api.get).toHaveBeenCalledWith("/quotes/Q1/context", { skipCache: true });
  expect($("[data-testid=quote-page-title]").textContent).toBe("AF-1 /1 · ZZ Ravi");
  expect($("[data-testid=quote-hl-valid]").textContent).toContain("expired");
  expect($("[data-testid=quote-page-tab-lines]").getAttribute("aria-selected")).toBe("true");
  expect($("[data-testid=quote-lines]").textContent).toContain("Living");
  expect($("[data-testid=quote-lines-totals]").textContent).toContain("Grand total");
  expect($("[data-testid=quote-page-edit]").getAttribute("href")).toBe("/quotes/ws/Q1");
  expect($("[data-testid=quote-page-sale]").textContent).toContain("SO-1");            // converted: the order, not Convert
  expect($("[data-testid=quote-page-convert]")).toBeNull();
  expect($("[data-testid=quote-page-approval]").textContent).toContain("approval");
  expect($("[data-testid=quote-side-balance]").textContent).toContain("47,260");
  expect($("[data-testid=quote-side-customer] a").getAttribute("href")).toBe("/customers/pub1");
  expect($("[data-testid=quote-side-lead]").textContent).toContain("ZZ Ravi");
});

test("Versions compares two versions through the server", async () => {
  mockSearch = new URLSearchParams("tab=versions");
  api.get.mockImplementation((url) => Promise.resolve({ data: url.includes("/compare") ? {
    older: 1, newer: 2, totals: { older: 54000, newer: 57000, difference: 3000 },
    added: [{ description: "ZZ Table", amount: 12000 }], removed: [{ description: "ZZ Lamp", amount: 4000 }],
    changed: [{ before: { description: "ZZ Sofa" }, after: { description: "ZZ Sofa", group: "Living" },
                changes: [{ field: "rate", before: 50000, after: 45000 }] }],
    unchanged: [],
  } : CONTEXT }));
  await mount();
  expect($("[data-testid=quote-version-1]").textContent).toContain("54,000");
  await act(async () => { $("[data-testid=quote-compare-run]").click(); });
  expect(api.get).toHaveBeenCalledWith("/quotes/Q1/versions/compare?older=1&newer=2", { skipCache: true });
  expect($("[data-testid=quote-compare-difference]").textContent).toContain("+");
  expect($("[data-testid=quote-compare-added]").textContent).toContain("ZZ Table");
  expect($("[data-testid=quote-compare-removed]").textContent).toContain("ZZ Lamp");
  expect($("[data-testid=quote-compare-changed]").textContent).toContain("Rate");
});

test("an admin converts an approved quotation from the page", async () => {
  mockUser = { id: "a", name: "ZZ Admin", role: "admin" };
  const fresh = { ...CONTEXT, quote: { ...CONTEXT.quote, approval: "approved" }, sale: null, records: {} , deal: { quoted: 67260 } };
  api.get.mockResolvedValue({ data: fresh });
  api.post.mockResolvedValue({ data: { id: "S2", sale_no: "SO-2" } });
  window.confirm = jest.fn(() => true);
  await mount();
  expect($("[data-testid=quote-side-money]")).toBeNull();                               // no order money without orders
  await act(async () => { $("[data-testid=quote-page-convert]").click(); });
  expect(api.post).toHaveBeenCalledWith("/convert/quote-to-sale/Q1");
  expect(mockNavigate).toHaveBeenCalledWith("/sales/S2");                               // straight to the new order
});

test("when the new order won't open for this person, the page stays on the quotation", async () => {
  mockUser = { id: "a", name: "ZZ Admin", role: "admin" };
  const fresh = { ...CONTEXT, quote: { ...CONTEXT.quote, approval: "approved" }, sale: null, records: {}, deal: { quoted: 67260 } };
  // The order belongs to the quotation's owner, outside this person's sales scope: its page would refuse them.
  api.get.mockImplementation((url) => url.startsWith("/sales/")
    ? Promise.reject({ response: { status: 404 } }) : Promise.resolve({ data: fresh }));
  api.post.mockResolvedValue({ data: { id: "S2", sale_no: "SO-2" } });
  window.confirm = jest.fn(() => true);
  await mount();
  await act(async () => { $("[data-testid=quote-page-convert]").click(); });
  expect(api.post).toHaveBeenCalledWith("/convert/quote-to-sale/Q1");
  expect(api.get).toHaveBeenCalledWith("/sales/S2/context", { skipCache: true });
  expect(mockNavigate).not.toHaveBeenCalled();                                          // reloads the quotation instead
});

test("a lost quotation offers no Convert", async () => {
  mockUser = { id: "a", name: "ZZ Admin", role: "admin" };
  const lost = { ...CONTEXT, quote: { ...CONTEXT.quote, approval: "approved", stage: "Lost", derived_status: "Lost" },
                 sale: null, records: {}, deal: { quoted: 67260 } };
  api.get.mockResolvedValue({ data: lost });
  await mount();
  expect($("[data-testid=quote-page-convert]")).toBeNull();
});

test("a missing quotation says so", async () => {
  api.get.mockRejectedValue({ response: { status: 404 } });
  await mount();
  expect($("[data-testid=err]").textContent).toContain("doesn't exist");
});

test("a name-only quotation shows its architect and traces visits, quotations, orders and meetings", async () => {
  mockSearch = new URLSearchParams("tab=history");
  api.get.mockResolvedValue({ data: {
    ...CONTEXT,
    quote: { ...CONTEXT.quote, customer: "ZZ Mrs Rao", customer_id: "", phone: "", architect_id: "A1", reference: "Ar. Meera",
             reference_type: "architect", reference_id: "A1" },
    customer: null,
    reference_link: { type: "architect", id: "A1", name: "Ar. Meera", contact_id: "K1", openable: true, firm: "Studio M" },
    trace: {
      visitors: [{ id: "V1", date: "2026-11-20", requirement: "Sofa" }],
      quotes: [{ id: "Q2", quote_no: "AF-2" }],
      sales: [],
      meets: [{ id: "M1", title: "Site walk", with_architect: true }],
    },
  } });
  await mount();
  const hl = $("[data-testid=quote-hl-reference]");
  expect(hl.textContent).toContain("Ar. Meera");
  expect(hl.querySelector("a").getAttribute("href")).toBe("/contacts/K1");
  expect($("[data-testid=quote-side-reference]").textContent).toContain("Studio M");
  const trace = $("[data-testid=quote-trace]");
  expect(trace.textContent).toContain("Showroom visits (1)");
  expect(trace.textContent).toContain("Other quotations (1)");
  expect(trace.textContent).toContain("Orders (0)");
  expect($("[data-testid=quote-trace-meets]").textContent).toContain("With the architect");
  expect($("[data-testid=quote-trace-quotes-row]").getAttribute("href")).toBe("/quotes/Q2");
});

test("the GST row shows the rate at 18% and only the amount at a negotiated rate", async () => {
  api.get.mockResolvedValue({ data: CONTEXT });
  await mount();
  expect($("[data-testid=quote-gst-label]").textContent).toBe("GST (18%)");
  act(() => root.unmount()); root = undefined; document.body.innerHTML = "";
  api.get.mockResolvedValue({ data: { ...CONTEXT, quote: { ...CONTEXT.quote, tax_pct: 9 }, totals: { ...CONTEXT.totals, tax_total: 5130 } } });
  await mount();
  expect($("[data-testid=quote-gst-label]").textContent).toBe("GST");
  expect($("[data-testid=quote-lines-totals]").textContent).not.toContain("9%");
  expect($("[data-testid=quote-lines-totals]").textContent).toContain("5,130");
});

test("Copy opens the copy dialog, makes the new quotation and opens it; Details shows where a copy came from", async () => {
  const copy = { ...CONTEXT, quote: { ...CONTEXT.quote, id: "Q1", copied_from_id: "Q0" },
                 copied_from: { id: "Q0", quote_no: "AF-0", customer: "ZZ Ravi" } };
  api.get.mockResolvedValue({ data: copy });
  api.post.mockResolvedValue({ data: { id: "Q9", quote_no: "AF-9" } });
  mockSearch = new URLSearchParams("tab=details");                                     // the open tab lives in ?tab=
  await mount();
  await act(async () => { $("[data-testid=quote-page-copy]").click(); });
  expect($("[data-testid=quote-copy-dialog]").textContent).toContain("Same customer (ZZ Ravi)");
  await act(async () => { $("[data-testid=quote-copy-save]").click(); });
  expect(api.post).toHaveBeenCalledWith("/quotes/Q1/copy", {});
  expect(mockNavigate).toHaveBeenCalledWith("/quotes/Q9");
  const from = $("[data-testid=quote-copied-from]");
  expect(from.textContent).toBe("AF-0 (ZZ Ravi)");
  expect(from.querySelector("a").getAttribute("href")).toBe("/quotes/Q0");
});
