import React, { act } from "react";
import { createRoot } from "react-dom/client";
import api from "@/lib/api";
import CustomerStatement, { fyStart } from "./CustomerStatement";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("@/components/BrandLogo", () => ({ CompanyLogo: () => <span>logo</span> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const STATEMENT = {
  start: "2026-04-01", end: "2026-06-30", opening: "15000.00", debit: "152000.00", credit: "80000.00",
  closing: "87000.00", closing_side: "owed", customer: { name: "Rao", code: "C-1" },
  lines: [
    { date: "2026-04-10", kind: "sale", ref: "SO-001", ref_id: "S1", detail: "Sales order", debit: "100000.00", credit: "", balance: "115000.00" },
    { date: "2026-04-10", kind: "receipt", ref: "PAY-1", ref_id: "P1", detail: "Receipt · Bank · Ref UTR123", debit: "", credit: "40000.00", balance: "75000.00" },
  ],
};

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
const q = (id) => el.querySelector(`[data-testid=${id}]`);

test("financial year starts on 1 April", () => {
  expect(fyStart("2026-12-12")).toBe("2026-04-01");
  expect(fyStart("2027-03-31")).toBe("2026-04-01");
  expect(fyStart("2027-04-01")).toBe("2027-04-01");
});

test("loads the customer's statement and shows opening, lines and closing", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/settings/office") ? { legal_name: "ARMADIO FURNITURE" } : STATEMENT }));
  const onClose = jest.fn();
  await act(async () => root.render(<CustomerStatement customerId="pub1" onClose={onClose} />));
  await flush();
  const call = api.get.mock.calls.find(([u]) => u.startsWith("/finance/customer-statement"));
  expect(call[0]).toMatch(/customer_id=pub1&start=\d{4}-04-01&end=\d{4}-\d{2}-\d{2}/);
  expect(q("statement-customer").textContent).toMatch(/Rao/);
  expect(q("statement-opening").textContent).toBe("₹15,000.00");
  expect(q("statement-table").textContent).toMatch(/Receipt · Bank · Ref UTR123/);
  expect(q("statement-closing").textContent).toBe("₹87,000.00");
  expect(el.textContent).toMatch(/owed by the customer/);
  expect(el.textContent).toMatch(/ARMADIO FURNITURE/);
  await act(async () => q("statement-close").click());
  expect(onClose).toHaveBeenCalled();
});

test("an advance shows as paid in advance, without a minus sign", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/settings/office") ? {}
    : { ...STATEMENT, closing: "-5000.00", closing_side: "advance", lines: [] } }));
  await act(async () => root.render(<CustomerStatement customerId="C-1" onClose={() => {}} />));
  await flush();
  expect(q("statement-closing").textContent).toBe("₹5,000.00");
  expect(el.textContent).toMatch(/paid in advance/);
  expect(el.textContent).toMatch(/Nothing in this period/);
});

test("changing the period clears the old figures and ignores a late answer for the old period", async () => {
  let resolveOld;
  api.get.mockImplementation((url) => {
    if (url.startsWith("/settings/office")) return Promise.resolve({ data: {} });
    if (url.includes("start=2026-05-01")) return Promise.resolve({ data: { ...STATEMENT, opening: "1.00" } });
    return new Promise((res) => { resolveOld = res; });
  });
  await act(async () => root.render(<CustomerStatement customerId="C-1" onClose={() => {}} />));
  const start = q("statement-start");
  const setter = Object.getOwnPropertyDescriptor(start.constructor.prototype, "value").set;
  await act(async () => { setter.call(start, "2026-05-01"); start.dispatchEvent(new Event("input", { bubbles: true })); });
  await flush();
  expect(q("statement-opening").textContent).toBe("₹1.00");
  await act(async () => resolveOld({ data: STATEMENT }));
  await flush();
  expect(q("statement-opening").textContent).toBe("₹1.00");
  expect(q("statement-print").disabled).toBe(false);
});
