import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ExpensesCard from "./ExpensesCard";
import QuickExpenseSheet from "./QuickExpenseSheet";
import { periodRange } from "@/pages/Cashbook";
import api from "@/lib/api";
import { MemoryRouter } from "react-router-dom";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/lib/image", () => ({ shrinkImage: jest.fn(async () => "data:image/jpeg;base64,AA") }));
let mockView = true;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u5", name: "Ravi" }, canDo: (m, a) => a !== "view" || mockView }) }));
jest.mock("@/context/PrivacyModeContext", () => ({ usePrivacyMode: () => ({ isOtherHidden: false }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, host;
const mount = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const type = async (el, value) => {
  const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { set.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
};
const btn = (text) => [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === text);
afterEach(() => { if (root) act(() => root.unmount()); root = null; document.body.innerHTML = ""; jest.clearAllMocks(); mockView = true; });

test("the period picker gives whole months in India time", () => {
  expect(periodRange("this", "2026-12-04")).toEqual({ start: "2026-12-01", end: "2026-12-31" });
  expect(periodRange("last", "2026-01-15")).toEqual({ start: "2025-12-01", end: "2025-12-31" });
  expect(periodRange("last", "2026-03-02")).toEqual({ start: "2026-02-01", end: "2026-02-28" });
  expect(periodRange("all")).toEqual({ start: "", end: "" });
});

test("Expenses related list shows the deal's spends with totals and a link to the deal P&L", async () => {
  api.get.mockResolvedValue({ data: { count: 2, approved: 600, waiting: 250, rows: [
    { id: "e1", kind: "wallet", date: "2026-11-21", category: "Transport", note: "Lorry to site", amount: 600, status: "Approved", wallet_id: "w1", wallet: "Ravi float", by: "Ravi", has_receipt: true },
    { id: "MR1", kind: "request", date: "2026-11-22", category: "Labour", note: "Cleaning", amount: 250, status: "Pending review", request_no: "MR-1" }] } });
  await mount(<MemoryRouter><ExpensesCard entity="project" id="P1" label="PM-101 · Anita" testid="x" /></MemoryRouter>);
  expect(api.get.mock.calls[0][0]).toBe("/records/project/P1/expenses?mask_other=false");
  const totals = document.querySelector("[data-testid=x-totals]").textContent;
  expect(totals).toContain("600");
  expect(totals).toContain("250");
  const list = document.querySelector("[data-testid=x-list]").textContent;
  expect(list).toContain("Transport · Lorry to site");
  expect(list).toContain("Money request MR-1");
  expect(document.querySelector("a[href='/finance/pnl?project_id=P1']")).not.toBeNull();
});

test("without the wallets grant the card asks nothing of the server but still lets a spend be logged", async () => {
  mockView = false;
  await mount(<MemoryRouter><ExpensesCard entity="quote" id="Q1" label="AF-2611-231" testid="x" /></MemoryRouter>);
  expect(api.get).not.toHaveBeenCalled();
  expect(document.querySelector("[data-testid=x-new]")).not.toBeNull();
});

test("a spend logged from a quotation goes to the chosen wallet tagged to that quotation", async () => {
  api.get.mockImplementation(async (url) => (url.startsWith("/cashbooks")
    ? { data: [{ id: "w1", book_name: "Ravi float", status: "ACTIVE", current_balance: 2000 }, { id: "w2", book_name: "HDFC", status: "ACTIVE", tally_ledger: "HDFC Bank" }] }
    : { data: { categories: ["Transport", "Tea"], receipt_required_above: 500 } }));
  api.post.mockResolvedValue({ data: { id: "e1", cashbook_id: "w1" } });
  const saved = jest.fn();
  await mount(<QuickExpenseSheet link={{ kind: "quote", id: "Q1", label: "AF-2611-231" }} onClose={() => {}} onSaved={saved} />);
  expect([...document.querySelectorAll("[data-testid=qe-wallet] option")].map((o) => o.value)).toEqual(["w1"]);  // Tally wallets can't take CRM spends
  await type(document.querySelector("[data-testid=qe-amount]"), "350");
  await click(btn("Tea"));
  await click(document.querySelector("[data-testid=qe-save]"));
  expect(api.post).toHaveBeenCalledWith("/cashbooks/w1/expense", expect.objectContaining({ amount: 350, category: "Tea", quote_id: "Q1", project_id: "", sale_id: "" }));
  expect(saved).toHaveBeenCalled();
});

test("a spend of the receipt limit or more is not sent without a photo", async () => {
  api.get.mockImplementation(async (url) => (url.startsWith("/cashbooks")
    ? { data: [{ id: "w1", book_name: "Ravi float", status: "ACTIVE" }] }
    : { data: { categories: ["Transport"], receipt_required_above: 500 } }));
  await mount(<QuickExpenseSheet onClose={() => {}} onSaved={() => {}} />);
  await type(document.querySelector("[data-testid=qe-amount]"), "800");
  await click(btn("Transport"));
  await click(document.querySelector("[data-testid=qe-save]"));
  expect(api.post).not.toHaveBeenCalled();
});

test("GST is sent only when the bill's GSTIN is given, and a bad GSTIN is refused on the phone", async () => {
  api.get.mockImplementation(async (url) => (url.startsWith("/cashbooks")
    ? { data: [{ id: "w1", book_name: "Ravi float", status: "ACTIVE" }] }
    : { data: { categories: ["Hardware"], receipt_required_above: 5000 } }));
  api.post.mockResolvedValue({ data: { id: "e1", cashbook_id: "w1" } });
  await mount(<QuickExpenseSheet onClose={() => {}} onSaved={() => {}} />);
  await type(document.querySelector("[data-testid=qe-amount]"), "1180");
  await click(btn("Hardware"));
  await click(document.querySelector("[data-testid=qe-has-gst]"));
  await type(document.querySelector("[data-testid=qe-gstin]"), "12345");
  await type(document.querySelector("[data-testid=qe-gst-amount]"), "180");
  await click(document.querySelector("[data-testid=qe-save]"));
  expect(api.post).not.toHaveBeenCalled();
  await type(document.querySelector("[data-testid=qe-gstin]"), "36abcde1234f1z5");
  expect(document.querySelector("[data-testid=qe-gst-split]").textContent).toContain("1,000");
  await click(document.querySelector("[data-testid=qe-save]"));
  expect(api.post).toHaveBeenCalledWith("/cashbooks/w1/expense", expect.objectContaining({
    amount: 1180, vendor_gstin: "36ABCDE1234F1Z5", gst_amount: 180, gst_igst: false }));
});
