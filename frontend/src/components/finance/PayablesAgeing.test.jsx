import React, { act } from "react";
import { createRoot } from "react-dom/client";
import api from "@/lib/api";
import PayablesAgeing from "./PayablesAgeing";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("@/components/BrandLogo", () => ({ CompanyLogo: () => <span>logo</span> }));
jest.mock("@/components/ui/Alert", () => ({ __esModule: true, default: ({ children }) => <div role="alert">{children}</div> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const BUCKETS = [{ id: "d0_30", label: "0–30 days" }, { id: "d31_60", label: "31–60 days" },
  { id: "d61_90", label: "61–90 days" }, { id: "d90_plus", label: "Over 90 days" }];
const ZERO = { d0_30: "0.00", d31_60: "0.00", d61_90: "0.00", d90_plus: "0.00" };
const AGEING = {
  as_of: "2026-06-30", currency: "INR", buckets: BUCKETS, hidden: 2, privacy: true, definition: "Committed purchases.",
  totals: { ...ZERO, d61_90: "40000.00", owed: "40000.00", on_order: "35000.00", advance: "15000.00", net: "25000.00", purchases: 2 },
  vendors: [{ vendor_id: "V1", vendor_name: "Sri Timber", ...ZERO, d61_90: "40000.00", owed: "40000.00",
    on_order: "35000.00", advance: "15000.00", net: "25000.00", purchases: 2 }],
  purchases: [],
};
const STATEMENT = { start: "2026-04-01", end: "2026-12-12", opening: "0.00", debit: "120000.00", credit: "95000.00",
  closing: "25000.00", closing_side: "owed", hidden: 0, vendor: { name: "Sri Timber", code: "VEN-001" },
  lines: [{ date: "2026-04-05", kind: "purchase", ref: "PO-001", ref_id: "PO1", detail: "Purchase order · bill ST-77",
    debit: "120000.00", credit: "", balance: "120000.00" }] };

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
const q = (id) => el.querySelector(`[data-testid=${id}]`);

test("shows creditors by age, with privacy mode on by default, and opens a vendor's statement", async () => {
  api.get.mockImplementation((url) => Promise.resolve({
    data: url.startsWith("/finance/payables") ? AGEING : url.startsWith("/settings/office") ? {} : STATEMENT }));
  await act(async () => root.render(<PayablesAgeing />));
  await flush();
  expect(api.get.mock.calls[0][0]).toMatch(/^\/finance\/payables\?as_of=\d{4}-\d{2}-\d{2}&mask_other=true$/);
  expect(q("payables-d61_90").textContent).toMatch(/₹40,000.00/);
  expect(q("payables-on_order").textContent).toMatch(/₹35,000.00/);
  expect(q("payables-advance").textContent).toMatch(/₹15,000.00/);
  expect(q("payables-owed").textContent).toBe("₹40,000.00");
  expect(q("payables-hidden").textContent).toMatch(/2 purchases are left out while privacy mode is on/);
  await act(async () => q("vendor-statement-V1").click());
  await flush();
  const call = api.get.mock.calls.find(([u]) => u.startsWith("/finance/vendor-statement"));
  expect(call[0]).toMatch(/vendor_id=V1&start=\d{4}-04-01&end=\d{4}-\d{2}-\d{2}&mask_other=true/);
  expect(q("vstatement-vendor").textContent).toBe("Sri Timber (VEN-001)");
  expect(q("vstatement-closing").textContent).toBe("₹25,000.00");
  expect(el.textContent).toMatch(/owed to the vendor/);
  await act(async () => q("vstatement-close").click());
  expect(q("vendor-statement")).toBeNull();
});

test("stays out of the way for someone without company-wide Cashbook access", async () => {
  api.get.mockRejectedValue({ response: { status: 403, data: { detail: "Not allowed" } } });
  await act(async () => root.render(<PayablesAgeing />));
  await flush();
  expect(q("payables-ageing")).toBeNull();
  expect(el.textContent).toBe("");
});

test("an advance on a vendor statement shows without a minus sign", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/finance/payables") ? AGEING
    : url.startsWith("/settings/office") ? {} : { ...STATEMENT, closing: "-15000.00", closing_side: "advance", lines: [], hidden: 1 } }));
  await act(async () => root.render(<PayablesAgeing />));
  await flush();
  await act(async () => q("vendor-statement-V1").click());
  await flush();
  expect(q("vstatement-closing").textContent).toBe("₹15,000.00");
  expect(el.textContent).toMatch(/paid in advance to the vendor/);
  expect(q("vstatement-hidden").textContent).toMatch(/1 purchase is left out/);
});
