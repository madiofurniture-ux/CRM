import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PaymentReminders from "./PaymentReminders";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn() } }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }), { virtual: true });
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/components/EmptyState", () => ({ __esModule: true, default: ({ title }) => <div>{title}</div> }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "a1", role: "admin" } }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const ROW = { kind: "invoice", id: "inv1", ref: "INV/1", customer: "ZZ Payer", phone: "9000000101", amount: 20000,
  stage: "overdue", stage_label: "Overdue", why: "10 days overdue", due_now: true, sent_count: 0,
  message: "Hi ZZ, Rs. 20,000 for INV/1 is 10 days overdue" };

test("today's reminders open WhatsApp with the message and record it; a call can be recorded instead", async () => {
  api.get.mockResolvedValue({ data: { rows: [ROW, { ...ROW, id: "inv2", due_now: false, why: "Reminded today" }], due_now: 1,
    due_now_amount: 20000, whatsapp_connected: false, settings: { auto: false, before_days: 3, every_days: 7, max_reminders: 6 } } });
  api.post.mockResolvedValue({ data: {} });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<PaymentReminders />); });
  expect($("[data-testid=reminder-inv2]")).toBeNull();                        // not due today: only under "All upcoming"
  const wa = $("[data-testid=reminder-wa-inv1]");
  expect(wa.getAttribute("href")).toContain("wa.me/919000000101");
  expect(decodeURIComponent(wa.getAttribute("href"))).toContain("10 days overdue");
  await act(async () => { wa.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true })); });
  expect(api.post).toHaveBeenCalledWith("/payment-reminders/sent", { kind: "invoice", id: "inv1", channel: "whatsapp-click" });
  await act(async () => { $("[data-testid=reminder-call-inv1]").click(); });
  expect(api.post).toHaveBeenLastCalledWith("/payment-reminders/sent", { kind: "invoice", id: "inv1", channel: "call" });
  await act(async () => { $("[data-testid=reminders-toggle]").click(); });
  expect($("[data-testid=reminder-inv2]").textContent).toContain("Reminded today");
});

test("hidden for someone without the receipts grant", async () => {
  api.get.mockRejectedValue({ response: { status: 403 } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<PaymentReminders />); });
  expect(host.innerHTML).toBe("");
});
