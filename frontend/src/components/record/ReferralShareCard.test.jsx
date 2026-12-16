import React, { act } from "react";
import { createRoot } from "react-dom/client";
import api from "@/lib/api";
import ReferralShareCard from "./ReferralShareCard";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/components/record/RecordPage", () => ({ RelatedCard: ({ title, children, testid }) => <section data-testid={testid}><h4>{title}</h4>{children}</section> }));
jest.mock("@/components/ArchitectPicker", () => ({ __esModule: true, default: () => <div data-testid="picker-stub" /> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const VIEW = {
  architect_id: "A1", architect_name: "Asha Rao", architect_type: "Interior Designer", pct: 10, base: 100000, share: 10000,
  collected: 59000, value: 118000, due_so_far: 5000, paid_out: 0, payable_now: 5000, can_edit: true, locked: false,
  payout: { id: "P1", status: "Earned", commission_amount: 10000 }, set_by: "boss", set_at: "",
};

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
const q = (id) => el.querySelector(`[data-testid=${id}]`);
const type = (node, value) => {
  const setter = Object.getOwnPropertyDescriptor(node.constructor.prototype, "value").set;
  setter.call(node, value);
  node.dispatchEvent(new Event("input", { bubbles: true }));
};

test("shows the referrer's share, what is due so far, and saves a new rate", async () => {
  api.get.mockResolvedValue({ data: VIEW });
  api.put.mockResolvedValue({ data: { ...VIEW, pct: 8, share: 8000, due_so_far: 4000, payable_now: 4000 } });
  await act(async () => root.render(<ReferralShareCard entity="sale" id="S1" />));
  await flush();
  expect(api.get).toHaveBeenCalledWith("/sales/S1/referral", { skipCache: true });
  expect(el.textContent).toMatch(/Asha Rao/);
  expect(q("referral-share-share").textContent).toMatch(/10,000/);
  expect(q("referral-share-payable").textContent).toMatch(/5,000/);
  await act(async () => q("referral-share-edit").click());
  await act(async () => type(q("referral-share-pct"), "8"));
  await act(async () => q("referral-share-save").click());
  await flush();
  expect(api.put).toHaveBeenCalledWith("/sales/S1/referral", { pct: 8 });
  expect(q("referral-share-share").textContent).toMatch(/8,000/);
});

test("stays hidden for someone without the Incentives grant", async () => {
  api.get.mockRejectedValue({ response: { status: 403 } });
  await act(async () => root.render(<ReferralShareCard entity="quote" id="Q1" />));
  await flush();
  expect(api.get).toHaveBeenCalledWith("/quotes/Q1/referral", { skipCache: true });
  expect(q("referral-share")).toBeNull();
});

test("an approved payout can't be changed from the card", async () => {
  api.get.mockResolvedValue({ data: { ...VIEW, locked: true, payout: { ...VIEW.payout, status: "Approved" } } });
  await act(async () => root.render(<ReferralShareCard entity="sale" id="S1" />));
  await flush();
  expect(q("referral-share-edit")).toBeNull();
  expect(el.textContent).toMatch(/Approved payouts are changed on Incentives/);
});
