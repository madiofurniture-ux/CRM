import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ArchitectPage from "./ArchitectPage";
import api from "@/lib/api";

const mockNavigate = jest.fn();
let mockSearch = new URLSearchParams();
const mockSetSearch = jest.fn((p) => { mockSearch = new URLSearchParams(p); });
let mockCan = () => true;
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn(), patch: jest.fn() } }));
jest.mock("react-router-dom", () => ({
  Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a>,
  useParams: () => ({ id: "A1" }),
  useNavigate: () => mockNavigate,
  useSearchParams: () => [mockSearch, mockSetSearch],
}));
// react-router-dom 7 re-exports react-router: mock it too, so RecordPage's useSearchParams never reaches the real
// router. Not virtual: react-router is installed, and a virtual mock of an installed package is cached by Jest's
// shared resolver and makes other suites in the same worker load the real router (see src/noVirtualMocks.test.js).
jest.mock("react-router", () => ({
  Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a>,
  useParams: () => ({ id: "A1" }),
  useNavigate: () => mockNavigate,
  useSearchParams: () => [mockSearch, mockSetSearch],
  useLocation: () => ({ pathname: "/architects/A1", search: "" }),
}));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: (...a) => mockCan(...a) }) }));
jest.mock("@/components/lightning/LightningShell", () => ({ ObjectTile: () => <span /> }));
jest.mock("@/components/guide/GuideProvider", () => ({ HelpButton: () => null }));
jest.mock("@/components/AttachmentPanel", () => ({ __esModule: true, default: () => <div data-testid="files" /> }));
jest.mock("@/components/PersonProfilePanel", () => ({ __esModule: true, default: () => <div data-testid="profile" /> }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/components/ErrorState", () => ({ __esModule: true, default: ({ title }) => <div data-testid="err">{title}</div> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const CONTEXT = {
  architect: { id: "A1", name: "Ar. Sameera", firm: "Studio S", type: "Architect", phone: "9876543210", assigned_to: "ZZ Rep" },
  records: {
    visitors: [{ id: "V1", date: "2026-11-02", name: "ZZ Ravi", walkin_type: "Visitor with Architect", converted_lead_id: "L1" }],
    leads: [{ id: "L1", name: "ZZ Ravi", stage: "New", date: "2026-11-02" }],
    quotes: [{ id: "Q1", quote_no: "AF-1", date: "2026-11-03", grand_total: 80000 }],
    sales: [{ id: "S1", sale_no: "SO-1", value: 80000 }],
  },
  customers: [{ id: "C1", public_id: "pub1", name: "ZZ Ravi", phone: "9000000001", walkins: 1, leads: 1, quoted_value: 80000, sales_value: 80000 }],
  payouts: [{ id: "OC1", period: "2026-11", commission_amount: 4000, status: "Earned" }],
  can_see_payouts: true,
  totals: { walkins: 1, customer_walkins: 1, leads: 1, quotes: 1, quoted_value: 80000, sales_value: 80000, orders: 1,
            referred_customers: 1, oc_earned: 4000, oc_paid: 0, oc_pending: 4000, lead_to_order_pct: 100,
            walkins_by_type: [{ type: "Referred by Architect", count: 0 }, { type: "Visitor with Architect", count: 1 }, { type: "Architect themselves", count: 0 }] },
  by_division: [{ division: "Furniture", walkins: 1, leads: 1, quotes: 1, quoted_value: 80000, orders: 1, sales_value: 80000 }],
  timeline: [],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); mockSearch = new URLSearchParams(); mockCan = () => true; });
const $ = (s) => document.querySelector(s);
async function mount() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<ArchitectPage />); });
}

test("shows the architect's numbers, referred customers and OC payments", async () => {
  api.get.mockResolvedValue({ data: CONTEXT });
  await mount();
  expect(api.get).toHaveBeenCalledWith("/architects/A1/context", { skipCache: true });
  expect($('[data-testid="architect-page-title"]').textContent).toBe("Ar. Sameera");
  expect($('[data-testid="arch-hl-walkins"]').textContent).toContain("1");
  expect($('[data-testid="arch-hl-sales"]').textContent).toContain("80,000");
  expect($('[data-testid="arch-hl-oc"]').textContent).toContain("4,000");
  expect($('[data-testid="arch-kpi-conversion"]').textContent).toContain("100%");
  expect($('[data-testid="arch-side-customers"] a').getAttribute("href")).toBe("/customers/pub1");
  expect($('[data-testid="arch-page-edit"]').getAttribute("href")).toBe("/architects?edit=A1");
  expect($('[data-testid="architect-page-tab-oc"]')).not.toBeNull();
});

test("walk-ins tab lists each walk-in with its type", async () => {
  api.get.mockResolvedValue({ data: CONTEXT });
  mockSearch = new URLSearchParams("tab=walkins");
  await mount();
  const row = $('[data-testid="arch-walkins-row"]');
  expect(row.textContent).toContain("Visitor with Architect");
  expect(row.querySelector("a").getAttribute("href")).toBe("/leads/L1");
});

test("no OC tab or numbers without the commissions grant", async () => {
  api.get.mockResolvedValue({ data: { ...CONTEXT, payouts: null, can_see_payouts: false } });
  mockCan = (m) => m !== "architects";
  await mount();
  expect($('[data-testid="architect-page-tab-oc"]')).toBeNull();
  expect($('[data-testid="arch-hl-oc"]')).toBeNull();
  expect($('[data-testid="arch-page-edit"]')).toBeNull();
});

test("the OC tab shows each referral share with its order, what is due and approves it", async () => {
  const oc = { id: "OC2", sale_id: "S9", sale_no: "MF-209", customer: "ZZ Ravi", division: "Furniture", rate_pct: 10,
               base_amount: 100000, base_kind: "before_gst", commission_amount: 10000, value: 118000, collected: 59000,
               due_so_far: 5000, payable_now: 5000, status: "Earned" };
  api.get.mockResolvedValue({ data: { ...CONTEXT, payouts: [oc], can_approve_payouts: true,
                                      totals: { ...CONTEXT.totals, oc_due_so_far: 5000, oc_payable_now: 5000 } } });
  api.patch.mockResolvedValue({ data: {} });
  mockSearch = new URLSearchParams("tab=oc");
  await mount();
  const row = $('[data-testid="arch-oc-row"]');
  expect(row.querySelector("a").getAttribute("href")).toBe("/sales/S9");
  expect(row.textContent).toContain("ZZ Ravi");
  expect(row.textContent).toContain("59,000 of");
  expect(row.textContent).toContain("5,000");
  await act(async () => { $('[data-testid="arch-oc-advance-OC2"]').click(); });
  expect(api.patch).toHaveBeenCalledWith("/commission-payouts/OC2/approve", {});
});

test("a missing architect says so", async () => {
  api.get.mockRejectedValue({ response: { status: 404 } });
  await mount();
  expect($('[data-testid="err"]').textContent).toMatch(/doesn't exist/);
});
