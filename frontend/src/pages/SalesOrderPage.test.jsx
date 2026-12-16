import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import SalesOrderPage from "./SalesOrderPage";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "Admin" }, canDo: () => true, canAccess: () => true }) }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisionLabel: "Division" }) }));
jest.mock("@/hooks/useWorkflow", () => ({ __esModule: true, default: () => ({ stages: [], stageOf: () => null, labels: {} }), stageErrorMessage: () => "x" }));
jest.mock("@/components/ActivityTimeline", () => () => <div data-testid="timeline-stub" />);
jest.mock("@/components/AttachmentPanel", () => () => <div />);
jest.mock("@/components/record/ContactRolesCard", () => () => <div data-testid="contacts-stub" />);
jest.mock("@/components/finance/ExpensesCard", () => (p) => <div data-testid="expenses-stub">{p.entity}:{p.id}</div>);
jest.mock("@/components/lightning/LightningShell", () => ({ ObjectTile: () => <span /> }));
jest.mock("@/components/guide/GuideProvider", () => ({ HelpButton: () => null }));
jest.mock("@/components/AmendOrderDialog", () => (p) => <div data-testid="amend-stub">{p.saleId}</div>);
jest.mock("@/components/record/PaymentSplitCard", () => (p) => <div data-testid="split-stub">{p.saleId}</div>);
jest.mock("@/components/record/ReferralShareCard", () => (p) => <div data-testid="referral-stub">{p.id}</div>);
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, host;
afterEach(() => { if (root) act(() => root.unmount()); root = null; document.body.innerHTML = ""; jest.clearAllMocks(); });

const CONTEXT = {
  sale: { id: "S1", sale_no: "SO-2612-01", customer: "Anita Rao", division: "Furniture", date: "2026-12-01", stage: "Confirmed",
          quote_id: "Q1", quote_ref: "AF-2612-240", by_user: "Ravi", delivery_status: "Dispatched",
          line_items: [{ id: "l1", description: "Sofa 3+1", qty: 1, rate: 100000, amount: 100000 }] },
  customer: { id: "C1", name: "Anita Rao", phone: "9876543210" },
  money: { value: 118000, tax_total: 18000, paid: 50000, balance: 68000, invoiced: 59000, to_invoice: 59000 },
  records: { quotes: [{ id: "Q1", quote_no: "AF-2612-240", stage: "Won" }], invoices: [{ id: "I1", invoice_no: "INV-1", status: "Sent", total: 59000 }] },
  challans: [{ id: "DC1", dc_no: "DC/26-27/001", status: "Dispatched", date: "2026-12-05" }],
  timeline: [],
};

test("the order page shows money, lines, related lists and its expenses", async () => {
  api.get.mockResolvedValue({ data: CONTEXT });
  api.post.mockResolvedValue({ data: {} });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => {
    root.render(<MemoryRouter initialEntries={["/sales/S1"]}><Routes><Route path="/sales/:id" element={<SalesOrderPage />} /></Routes></MemoryRouter>);
  });
  expect(api.get.mock.calls[0][0]).toBe("/sales/S1/context");
  expect(document.querySelector("[data-testid=so-page-title]").textContent).toContain("SO-2612-01");
  expect(document.querySelector("[data-testid=so-hl-balance]").textContent).toContain("68,000");
  expect(document.querySelector("[data-testid=so-hl-to-invoice]").textContent).toContain("59,000");
  expect(document.querySelector("[data-testid=so-lines]").textContent).toContain("Sofa 3+1");
  expect(document.querySelector("[data-testid=expenses-stub]").textContent).toBe("sale:S1");
  expect(document.querySelector("a[href='/quotes/Q1']")).not.toBeNull();
  await act(async () => { document.querySelector("[data-testid=so-page-tab-related]").click(); });
  expect(document.querySelector("[data-testid=so-challans]").textContent).toContain("DC/26-27/001");
});

test("the Amendments tab lists each amendment with who, why and what changed", async () => {
  const amendments = [{ id: "A1", amendment_no: 1, by: "Meena", at: "2026-12-10T10:00:00Z", reason: "Customer asked",
    before: { value: 118000 }, after: { value: 153400 },
    changes: [{ kind: "changed", line_id: "l1", label: "Sofa 3+1", fields: { qty: [1, 2], amount: [100000, 200000] } },
              { kind: "added", line_id: "n1", label: "Accent chair", after: { qty: 2, rate: 5000 } }],
    term_changes: { discount: [0, 1000] } }];
  api.get.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/amendments") ? { amendments } : CONTEXT }));
  api.post.mockResolvedValue({ data: {} });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => {
    root.render(<MemoryRouter initialEntries={["/sales/S1?tab=amendments"]}><Routes><Route path="/sales/:id" element={<SalesOrderPage />} /></Routes></MemoryRouter>);
  });
  const text = document.querySelector("[data-testid=so-amendments]").textContent;
  expect(text).toContain("Amendment 1");
  expect(text).toContain("Reason: Customer asked");
  expect(text).toContain("qty 1 → 2");
  expect(text).toContain("Added Accent chair");
  expect(text).toContain("Discount: 0 → 1,000");
  expect(document.querySelector("[data-testid=so-amend]")).toBeNull();        // no Amend button without the access
  expect(document.querySelector("[data-testid=amend-stub]")).toBeNull();
});

function InvoicesProbe() {
  const loc = useLocation();
  return <div data-testid="invoices-probe">{loc.pathname}{loc.search}</div>;
}

test("Tax invoice lands on the invoice it made, not the whole invoice list", async () => {
  api.get.mockResolvedValue({ data: CONTEXT });
  api.post.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/invoices/from-sale/") ? { id: "I2", invoice_no: "INV/26-27/007" } : {} }));
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => {
    root.render(<MemoryRouter initialEntries={["/sales/S1"]}><Routes>
      <Route path="/sales/:id" element={<SalesOrderPage />} />
      <Route path="/invoices" element={<InvoicesProbe />} />
    </Routes></MemoryRouter>);
  });
  await act(async () => { document.querySelector("[data-testid=so-invoice]").click(); });
  expect(api.post).toHaveBeenCalledWith("/invoices/from-sale/S1");
  expect(document.querySelector("[data-testid=invoices-probe]").textContent).toBe("/invoices?q=INV%2F26-27%2F007");
});
