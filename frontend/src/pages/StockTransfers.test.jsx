import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StockTransfers from "./StockTransfers";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), message: jest.fn() } }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title }) => <h1>{title}</h1> }));
jest.mock("@/components/EmptyState", () => ({ __esModule: true, default: ({ title }) => <p>{title}</p> }));
let mockUser = { id: "s1", role: "user" };
let mockRights = { create: true, edit: true };
jest.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ user: mockUser, canDo: (_m, action) => action === "view" || !!mockRights[action] }),
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

const SITES = [
  { id: "kondapur", name: "Kondapur Showroom", kind: "showroom", default: true },
  { id: "bollaram", name: "Bollaram Godown", kind: "godown", default: false },
];
const transfer = (status, extra = {}) => ({
  id: "t1", transfer_no: "TR/26-27/0001", status, date: "2026-12-17", from_site: "kondapur", to_site: "bollaram",
  from_name: "Kondapur Showroom", to_name: "Bollaram Godown", pieces: 4, note: "",
  lines: [{ inventory_id: "i1", sku: "ZZ-CHAIR", name: "ZZ chair", unit: "pcs", qty: 4, at_source: 10 }], ...extra,
});

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks();
  mockUser = { id: "s1", role: "user" }; mockRights = { create: true, edit: true }; });
const $ = (sel) => document.querySelector(sel);
const mount = async (rows, sites = SITES, sheet = null) => {
  api.get.mockImplementation((url) => {
    if (url.startsWith("/stock-transfers?")) return Promise.resolve({ data: { rows, sites } });
    if (url === "/stock-sites") return Promise.resolve({ data: { sites } });
    if (url.startsWith("/stock-transfers/")) return Promise.resolve({ data: sheet });
    if (url.startsWith("/inventory/lookup")) {
      return Promise.resolve({ data: [{ sku: "ZZ-CHAIR", name: "ZZ chair", unit: "pcs", on_hand: 10 },
        { sku: "ZZ-SET", name: "ZZ set", set: true }] });
    }
    return Promise.reject(new Error(url));
  });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<StockTransfers />); });
};
const type = async (el, value) => {
  await act(async () => {
    const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
};

test("a new transfer picks items by code and saves once per opened form", async () => {
  await mount([], SITES, transfer("Draft"));
  expect($("[data-testid=tr-sites]").textContent).toContain("Bollaram Godown");
  await act(async () => { $("[data-testid=tr-new]").click(); });
  expect($("[data-testid=tr-from]").value).toBe("kondapur");                    // main site first
  expect($("[data-testid=tr-to]").value).toBe("bollaram");
  expect($("[data-testid=tr-save]").disabled).toBe(true);                       // nothing to move yet

  await type($("[data-testid=tr-search]"), "zz");
  await act(async () => { await new Promise((r) => setTimeout(r, 320)); });
  expect(api.get).toHaveBeenCalledWith("/inventory/lookup?source=stock&limit=15&q=zz", { skipCache: true });
  expect($("[data-testid=tr-pick-ZZ-SET]")).toBeNull();                         // product sets aren't stock pieces
  await act(async () => { $("[data-testid=tr-pick-ZZ-CHAIR]").click(); });
  await type($("[data-testid=tr-qty-ZZ-CHAIR]"), "4");

  api.post.mockResolvedValue({ data: transfer("Draft") });
  await act(async () => { $("[data-testid=tr-save]").click(); });
  const [url, body] = api.post.mock.calls[0];
  expect(url).toBe("/stock-transfers");
  expect(body).toMatchObject({ from_site: "kondapur", to_site: "bollaram", lines: [{ sku: "ZZ-CHAIR", qty: "4" }] });
  expect(body.request_id).toBeTruthy();
  await act(async () => {});
  expect($("[data-testid=tr-sheet]")).not.toBeNull();                          // opens the saved draft
});

test("a draft is sent, then received; a short source stops the send", async () => {
  await mount([transfer("Draft")], SITES, transfer("Draft", { lines: [{ ...transfer("Draft").lines[0], at_source: 2 }] }));
  await act(async () => { $("[data-testid=tr-row-t1]").click(); });
  expect($("[data-testid=tr-short]").textContent).toContain("Kondapur Showroom has fewer pieces");
  expect($("[data-testid=tr-dispatch]").disabled).toBe(true);
  await act(async () => { root.unmount(); });
  root = undefined;

  await mount([transfer("Draft")], SITES, transfer("Draft"));
  await act(async () => { $("[data-testid=tr-row-t1]").click(); });
  expect($("[data-testid=tr-short]")).toBeNull();
  api.post.mockResolvedValueOnce({ data: transfer("Dispatched", { dispatched_by: "Sana" }) });
  await act(async () => { $("[data-testid=tr-dispatch]").click(); });
  expect(api.post).toHaveBeenCalledWith("/stock-transfers/t1/stage", { stage: "Dispatched" });
  expect($("[data-testid=tr-status]").textContent).toBe("On the way");
  expect($("[data-testid=tr-dispatch]")).toBeNull();

  api.post.mockResolvedValueOnce({ data: transfer("Received", { received_by: "Ravi" }) });
  await act(async () => { $("[data-testid=tr-receive]").click(); });
  expect(api.post).toHaveBeenLastCalledWith("/stock-transfers/t1/stage", { stage: "Received" });
  expect($("[data-testid=tr-status]").textContent).toBe("Received");
  expect($("[data-testid=tr-receive]")).toBeNull();
});

test("with one site there is nothing to move; only an admin edits sites", async () => {
  await mount([], [SITES[0]]);
  expect($("[data-testid=tr-new]")).toBeNull();
  expect($("[data-testid=tr-sites-edit]")).toBeNull();
  expect($("[data-testid=tr-sites]").textContent).toContain("Ask an admin");
  await act(async () => { root.unmount(); });
  root = undefined;

  mockUser = { id: "a1", role: "admin" };
  await mount([], [SITES[0]]);
  await act(async () => { $("[data-testid=tr-sites-edit]").click(); });
  await act(async () => { $("[data-testid=tr-site-add]").click(); });
  await type($("[data-testid=tr-site-name-1]"), "Bollaram Godown");
  api.put.mockResolvedValue({ data: { sites: SITES } });
  await act(async () => { $("[data-testid=tr-sites-save]").click(); });
  expect(api.put).toHaveBeenCalledWith("/stock-sites", { sites: [
    SITES[0], { name: "Bollaram Godown", kind: "godown", address: "", default: false }] });
});

test("someone who can only look sees transfers but no buttons", async () => {
  mockRights = {};
  await mount([transfer("Dispatched")], SITES, transfer("Dispatched"));
  expect($("[data-testid=tr-new]")).toBeNull();
  await act(async () => { $("[data-testid=tr-row-t1]").click(); });
  expect($("[data-testid=tr-receive]")).toBeNull();
});
