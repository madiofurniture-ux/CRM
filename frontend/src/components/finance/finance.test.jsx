import React, { act } from "react";
import { createRoot } from "react-dom/client";
import TallyPushPanel from "./TallyPushPanel";
import ReceivablesAgeing, { inrExact } from "./ReceivablesAgeing";
import api from "@/lib/api";

jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
let mockApprove = true;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: (m, a) => a !== "approve" || mockApprove }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, host;
const mount = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const btn = (text) => [...document.querySelectorAll("button")].find((b) => b.textContent.includes(text));
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; jest.clearAllMocks(); mockApprove = true; });

const outbox = { items: [{ id: "o1", ref: "INV/26-27/0001", kind: "invoice", status: "failed", queued_at: "2026-10-01T10:00:00Z", message: "Ledger 'Sales' does not exist" }], counts: { failed: 1, sent: 3 } };
const mockGets = () => api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/finance/tally/mapping")
  ? { mapping: { sales_ledger: "Sales", sales_ledgers_by_rate: {}, receipt_ledgers: {} }, receipt_modes: ["Bank", "UPI"] } : outbox }));

test("shows what Tally said, retries a failed item, and queues invoices from a date", async () => {
  mockGets();
  api.post.mockResolvedValue({ data: { results: [{ id: "i1", ref: "INV/1", status: "skipped", message: "status Draft: issue it first" }], counts: { queued: 2, skipped: 1 } } });
  await mount(<TallyPushPanel />);
  expect(document.body.textContent).toContain("Ledger 'Sales' does not exist");
  expect(document.body.textContent).toContain("failed: 1");
  await click(btn("Retry"));
  expect(api.post).toHaveBeenCalledWith("/finance/tally/outbox/o1/retry");
  await click(btn("Queue issued invoices"));
  expect(api.post).toHaveBeenCalledWith("/finance/tally/outbox/queue", expect.objectContaining({ kind: "invoice" }));
  expect(document.body.textContent).toContain("2 queued, 1 skipped");
  expect(document.body.textContent).toContain("issue it first");
});

test("without approve rights the mapping is read-only and nothing can be queued or retried", async () => {
  mockApprove = false; mockGets();
  await mount(<TallyPushPanel />);
  expect(btn("Queue issued invoices")).toBeUndefined();
  expect(btn("Retry")).toBeUndefined();
  expect(btn("Save mapping")).toBeUndefined();
  expect([...document.querySelectorAll("input")].every((i) => i.disabled || i.type === "date")).toBe(true);
});

test("ageing shows each bucket and the total, and re-asks when the basis changes", async () => {
  api.get.mockResolvedValue({ data: { as_of: "2026-12-31", basis: "due", currency: "INR", definition: "Issued invoices…",
    buckets: [{ id: "current", label: "Not yet due" }, { id: "d1_30", label: "1–30 days" }],
    totals: { current: "1000.00", d1_30: "250.50", total: "1250.50" },
    customers: [{ customer: "Test Customer", customer_id: "c1", current: "1000.00", d1_30: "250.50", total: "1250.50", invoices: 2 }],
    invoices: [{ no_due_date: true }] } });
  await mount(<ReceivablesAgeing />);
  expect(document.querySelector("[data-testid=ageing-d1_30]").textContent).toContain("₹250.50");
  expect(document.body.textContent).toContain("₹1,250.50");
  expect(document.body.textContent).toContain("aged from their invoice date");
  const select = document.querySelector("select");
  await act(async () => { Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(select, "invoice"); select.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(api.get.mock.calls.at(-1)[0]).toContain("basis=invoice");
});

test("exact rupee formatting keeps paise and Indian grouping", () => {
  expect(inrExact("0.07")).toBe("₹0.07");
  expect(inrExact("1234567.5")).toBe("₹12,34,567.50");
  expect(inrExact("-302906.00")).toBe("-₹3,02,906.00");
  expect(inrExact("abc")).toBe("—");
});
