import React, { act } from "react";
import { createRoot } from "react-dom/client";
import TallyWalletsPanel from "./TallyWalletsPanel";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);

test("an administrator links a Tally ledger to a wallet or makes a new one", async () => {
  api.get.mockResolvedValue({ data: {
    ledgers: [{ name: "HDFC Bank", group: "Bank Accounts", balance: 245000, wallet: null },
              { name: "Cash", group: "Cash-in-Hand", balance: 12000, wallet: { id: "w2", book_name: "Cash" } }],
    wallets: [{ id: "w1", book_name: "B.T", tally_ledger: "", status: "ACTIVE" }, { id: "w2", book_name: "Cash", tally_ledger: "Cash" }] } });
  api.post.mockResolvedValue({ data: {} });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<TallyWalletsPanel isAdmin />); });
  expect($("[data-testid=tally-wallet-rows]").textContent).toContain("Cash");
  const sel = $("[data-testid='tally-link-HDFC Bank']");
  expect([...sel.options].map((o) => o.textContent)).toEqual(["Link to a wallet…", "New wallet “HDFC Bank”", "B.T"]);
  await act(async () => { sel.value = "w1"; sel.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(api.post).toHaveBeenCalledWith("/finance/tally/cash-ledgers/link", { ledger: "HDFC Bank", cashbook_id: "w1" });
});
