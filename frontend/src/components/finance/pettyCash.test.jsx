import React, { act } from "react";
import { createRoot } from "react-dom/client";
import TallyPettyPanel from "./TallyPettyPanel";
import PettyCashStatement from "./PettyCashStatement";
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

const settings = {
  mapping: { default_expense_ledger: "ZZ Misc", wallet_ledgers: { w1: "ZZ Petty Ravi" }, expense_ledgers: {} },
  categories: ["Fuel", "Tea"], tally_cash_ledgers: [{ name: "ZZ HDFC Bank", group: "Bank Accounts" }],
  wallets: [{ id: "w1", book_name: "ZZ Ravi float", status: "ACTIVE", follows_tally: "" },
    { id: "w2", book_name: "ZZ HDFC", status: "ACTIVE", follows_tally: "ZZ HDFC Bank" }],
};

test("maps CRM-only wallets, leaves Tally wallets out, and queues petty cash from a date", async () => {
  api.get.mockResolvedValue({ data: settings });
  api.put.mockResolvedValue({ data: { mapping: settings.mapping } });
  api.post.mockResolvedValue({ data: { results: [{ id: "e9", ref: "ZZ Ravi float · 2026-11-02 · ₹400", status: "skipped", message: "paid to a vendor: record it in Tally against the vendor's bill" }], counts: { queued: 3, skipped: 1 } } });
  await mount(<TallyPettyPanel />);
  expect(document.querySelector("[data-testid=petty-wallet-w1]").value).toBe("ZZ Petty Ravi");
  expect(document.querySelector("[data-testid=petty-wallet-w2]")).toBeNull();
  expect(document.body.textContent).toContain("Following Tally already (not sent back): ZZ HDFC");
  await click(btn("Save petty cash ledgers"));
  expect(api.put).toHaveBeenCalledWith("/finance/tally/petty-mapping", { mapping: expect.objectContaining({ default_expense_ledger: "ZZ Misc" }) });
  await click(btn("Queue petty cash"));
  expect(api.post).toHaveBeenCalledWith("/finance/tally/petty/queue", expect.objectContaining({ from: expect.any(String) }));
  expect(document.body.textContent).toContain("3 queued, 1 skipped");
  expect(document.body.textContent).toContain("against the vendor's bill");
});

test("without approve rights nothing can be saved or queued", async () => {
  mockApprove = false;
  api.get.mockResolvedValue({ data: settings });
  await mount(<TallyPettyPanel />);
  expect(btn("Queue petty cash")).toBeUndefined();
  expect(btn("Save petty cash ledgers")).toBeUndefined();
  expect(document.querySelector("[data-testid=petty-wallet-w1]").disabled).toBe(true);
});

test("statement shows each wallet, its checks, and offers the top-up to the limit", async () => {
  const onTopUp = jest.fn();
  api.get.mockResolvedValue({ data: { receipt_required_above: 500, by_category: [{ category: "Fuel", amount: 400 }],
    totals: { opening: 5700, money_in: 0, money_out: 650, closing: 5050, pending: 700, pending_count: 1 },
    wallets: [{ id: "w1", book_name: "ZZ Ravi float", opening: 5700, money_in: 0, money_out: 650, closing: 5050, pending: 700, pending_count: 1,
      by_category: [{ category: "Fuel", amount: 400 }], missing_receipts: 1, in_tally: true, not_in_tally: 2, top_up_needed: 4950, follows_tally: "" }] } });
  await mount(<PettyCashStatement maskOther={false} onTopUp={onTopUp} />);
  expect(api.get.mock.calls[0][0]).toMatch(/^\/cashbooks-statement\?start=\d{4}-\d{2}-01&end=.*&mask_other=false$/);
  const row = document.querySelector("[data-testid=statement-w1]").textContent;
  expect(row).toContain("₹5,050");
  expect(row).toContain("1 without receipt");
  expect(row).toContain("2 not in Tally");
  await click(btn("Top up"));
  expect(onTopUp).toHaveBeenCalledWith("w1", 4950);
});

test("masked statement shows no figures", async () => {
  api.get.mockResolvedValue({ data: { by_category: [], totals: {}, wallets: [{ id: "w1", book_name: "ZZ", opening: null, money_in: null,
    money_out: null, closing: null, pending: null, pending_count: 0, by_category: [], missing_receipts: 0, in_tally: false, not_in_tally: 0, top_up_needed: null }] } });
  await mount(<PettyCashStatement />);
  expect(document.querySelector("[data-testid=statement-w1]").textContent).toContain("••••••");
  expect(document.querySelector("[data-testid=statement-w1]").textContent).not.toContain("₹");
});
