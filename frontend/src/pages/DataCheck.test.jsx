import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DataCheck from "./DataCheck";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: () => "" }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title, actions }) => <div><h1>{title}</h1>{actions}</div> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const n = (o = {}) => ({ total: 0, with_customer: 0, linkable_now: 0, with_architect: 0, architect_linkable: 0, ...o });
const REPORT = {
  summary: { leads: n({ total: 3, unreadable_phone: 1, other_number: 1 }), visitors: n(), projects: n() },
  architect_links: [{ collection: "leads", id: "l6", name: "ZZ Via Walk", reference: "", architect: "Gangadhar",
    why: "the walk-in it came from is linked" }],
  ambiguous_architects: [{ reference: "Ar. Suresh", count: 2, records: [{ name: "ZZ One" }, { name: "ZZ Two" }],
    candidates: [{ id: "s1", name: "Suresh Rao", firm: "" }, { id: "s2", name: "Suresh Babu", firm: "SB Designs" }] }],
  unmatched_architects: [{ name: "Gangadar", count: 1, references: ["Ar Gangadar"], similar: [{ id: "g1", name: "Gangadhar" }] }],
  lead_gaps: [{ id: "l3", name: "ZZ Alt", phone: "9000000091", date: "2026-10-01",
    why: "another customer's other number: link by hand (Link everything would make a new card)",
    candidates: [{ id: "c1", name: "ZZ Anil", why: "has it as the other number" }] }],
  visitor_gaps: [], duplicate_leads: [],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);

test("shows why each suggestion is made, what is ambiguous and what a new card might duplicate", async () => {
  api.get.mockResolvedValue({ data: REPORT });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<DataCheck />); });
  expect(document.body.textContent).toContain("Gangadhar · the walk-in it came from is linked");
  expect($("[data-testid='ambiguous-Ar. Suresh']").textContent).toBe("could be Suresh Rao or Suresh Babu (SB Designs)");
  expect($("[data-testid=similar-Gangadar]").textContent).toBe("similar: Gangadhar");
  expect($("[data-testid=gap-l3]").textContent).toContain("possible: ZZ Anil (has it as the other number)");
  expect(document.body.textContent).toContain("1 with a phone that can't be read");

  api.post.mockResolvedValue({ data: { report: REPORT, done: { customer_links: {}, architect_links: {}, architects_created: 0,
    architects_skipped: [{ name: "Suresh", why: "could be Suresh Rao, Suresh Babu" }] } } });
  await act(async () => { $("[data-testid=data-check-fix]").click(); });
  expect(api.post).toHaveBeenCalledWith("/admin/data-check/fix", { create_architects: [] }, { timeout: 300000 });
  expect($("[data-testid=data-check-skipped]").textContent).toContain("Suresh (could be Suresh Rao, Suresh Babu)");
});

test("lists walk-ins left without a contact card or lead, and what Link everything did for walk-ins", async () => {
  const report = { ...REPORT,
    summary: { ...REPORT.summary, visitors: n({ total: 6, with_lead: 1, lead_linkable: 2, lead_by_hand: 1,
      with_contact: 0, contact_linkable: 5, contact_left: 1 }) },
    contact_gaps: [{ id: "v6", name: "", phone: "", date: "2026-10-02", why: "no phone number" }],
    walk_in_lead_unsure: [{ phone: "9000000404", walk_ins: [{ id: "v4", name: "ZZ Dev", date: "2026-10-03" }],
      leads: [{ id: "l4", name: "ZZ Dev", date: "2026-10-03" }, { id: "l5", name: "ZZ Dev again", date: "2026-10-04" }] }] };
  api.get.mockResolvedValue({ data: report });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<DataCheck />); });
  expect(document.body.textContent).toContain("2 more can be linked · 1 to link by hand");
  expect(document.body.textContent).toContain("5 can get one now · 1 need fixing first");
  expect($("[data-testid=contact-gap-v6]").textContent).toBe("no phone number");
  expect($("[data-testid=walk-in-unsure-9000000404]").textContent).toContain("ZZ Dev again");

  api.post.mockResolvedValue({ data: { report, done: { customer_links: {}, architect_links: {}, architects_created: 0,
    walk_in_links: { "walk-ins matched to a lead by phone": 1 },
    contacts: { "contact cards made": 0, "walk-ins given a contact card": 5 } } } });
  await act(async () => { $("[data-testid=data-check-fix]").click(); });
  expect($("[data-testid=data-check-done]").textContent).toContain("1 walk-ins matched to a lead by phone · 5 walk-ins given a contact card");
  expect($("[data-testid=data-check-done]").textContent).not.toContain("contact cards made");
});

test("quotations with no lead: check shows what the run will do, then runs it", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/admin/quote-leads"
    ? { quotes: 5, join_existing: 1, new_leads: 3, new_quotes: 4, by_outcome: { open: 2, won: 1, lost: 0 },
        new: [{ name: "ZZ Meera", division: "Furniture", quotes: 2 }], last_run: null }
    : REPORT }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<DataCheck />); });
  await act(async () => { $("[data-testid=quote-leads-preview]").click(); });
  expect($("[data-testid=quote-leads-summary]").textContent).toContain("5 quotations with no lead");
  expect(document.body.textContent).toContain("ZZ Meera · Furniture (2 quotations)");
  api.post.mockResolvedValue({ data: { quotes: 5, made: 3 } });
  await act(async () => { $("[data-testid=quote-leads-apply]").click(); });
  expect(api.post).toHaveBeenCalledWith("/admin/quote-leads", {}, { timeout: 300000 });
});

test("receipts from Payments & Tax Invoices: one that may already be recorded starts unticked", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/admin/finance-payments/ledger"
    ? { count: 2, total: 10000, rows: [
        { id: "f1", date: "2026-12-02", sale_no: "MF 001", project_id: "p1", bank: 0, other: 3000, total: 3000, may_be_recorded: false },
        { id: "f2", date: "2026-12-03", sale_no: "MF 001", project_id: "p1", bank: 0, other: 7000, total: 7000, may_be_recorded: true }] }
    : REPORT }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<DataCheck />); });
  await act(async () => { $("[data-testid=split-receipts-preview]").click(); });
  expect($("[data-testid=split-receipts-summary]").textContent).toContain("2 receipts");
  expect($("[data-testid=split-receipt-f1]").checked).toBe(true);
  expect($("[data-testid=split-receipt-f2]").checked).toBe(false);
  expect(document.body.textContent).toContain("may already be recorded");
  api.post.mockResolvedValue({ data: { added: [{ id: "f1", payments: ["x"] }] } });
  await act(async () => { $("[data-testid=split-receipts-apply]").click(); });
  expect(api.post).toHaveBeenCalledWith("/admin/finance-payments/ledger", { ids: ["f1"] }, { timeout: 300000 });
});

test("integrity check lists rules waiting on duplicates and checks again", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/admin/integrity"
    ? { rules: [
        { collection: "leads", field: "visitor_id", rule: "A walk-in makes one lead", enforced: true, duplicates: [] },
        { collection: "sales", field: "sale_no", rule: "A sales order number is used once", enforced: false,
          duplicates: [{ value: "MF 007", count: 2, ids: ["s1", "s2"] }] }] }
    : REPORT }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<DataCheck />); });
  await act(async () => { $("[data-testid=integrity-look]").click(); });
  expect($("[data-testid=integrity-summary]").textContent).toContain("1 of 2 rules are on");
  const row = $("[data-testid=integrity-sales-sale_no]");
  expect(row.textContent).toContain("MF 007 on 2 records");
  expect(row.querySelector("a").getAttribute("href")).toBe("/sales/s1");
  api.post.mockResolvedValue({ data: { result: {}, rules: [
    { collection: "sales", field: "sale_no", rule: "A sales order number is used once", enforced: true, duplicates: [] }] } });
  await act(async () => { $("[data-testid=integrity-recheck]").click(); });
  expect(api.post).toHaveBeenCalledWith("/admin/integrity/check", {}, { timeout: 300000 });
  expect($("[data-testid=integrity-summary]").textContent).toContain("All 1 rules are on");
});

test("shape rules list waiting collections with this company's records and check again", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/admin/validators"
    ? { level: "moderate", action: "error", collections: [
        { collection: "opportunities", rules: { tenant_id: "id", lead_id: "id" }, state: "applied", failing_here: 0, examples: [] },
        { collection: "quotes", rules: { tenant_id: "id", lead_id: "id?" }, state: "skipped", reason: "held back",
          failing_here: 3, examples: [{ id: "q9", problems: ["lead_id is not text"] }] }] }
    : REPORT }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<DataCheck />); });
  await act(async () => { $("[data-testid=validators-look]").click(); });
  expect($("[data-testid=validators-summary]").textContent).toContain("1 of 2 rules are on");
  const row = $("[data-testid=validator-quotes]");
  expect(row.textContent).toContain("Waiting");
  expect(row.textContent).toContain("3 records, first 1");
  expect(row.textContent).toContain("lead_id is not text");
  expect(row.querySelector("a").getAttribute("href")).toBe("/quotes/q9");
  api.post.mockResolvedValue({ data: { collections: [
    { collection: "quotes", rules: { tenant_id: "id" }, state: "applied", failing_here: 0, examples: [] }] } });
  await act(async () => { $("[data-testid=validators-recheck]").click(); });
  expect(api.post).toHaveBeenCalledWith("/admin/validators/check", {}, { timeout: 300000 });
  expect($("[data-testid=validators-summary]").textContent).toContain("All 1 rules are on");
});

test("vendor order move shows before and after and moves what is missing", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/admin/vendor-orders/merge"
    ? { plan: { to_copy: 1, to_refresh: 0, already_copied: 2, changed_in_both: [], id_clashes: [] },
        check: { originals: 3, merged: 2, missing_from_merged: ["MO-9"], only_in_merged: 0,
          vendor_order_cost_originals: 30000, vendor_order_cost_merged: 20000, purchase_orders: 4 } }
    : REPORT }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<DataCheck />); });
  await act(async () => { $("[data-testid=vo-merge-look]").click(); });
  expect($("[data-testid=vo-merge-summary]").textContent).toContain("Before: 3 orders");
  expect($("[data-testid=vo-merge-missing]").textContent).toContain("MO-9");
  api.post.mockResolvedValue({ data: { result: { copied: 1, refreshed: 0, changed_in_both: [], id_clashes: [] },
    check: { originals: 3, merged: 3, missing_from_merged: [], only_in_merged: 0,
      vendor_order_cost_originals: 30000, vendor_order_cost_merged: 30000, purchase_orders: 4 } } });
  await act(async () => { $("[data-testid=vo-merge-run]").click(); });
  expect(api.post).toHaveBeenCalledWith("/admin/vendor-orders/merge", {}, { timeout: 300000 });
  expect($("[data-testid=vo-merge-summary]").textContent).toContain("All 3 vendor orders are in place");
});
