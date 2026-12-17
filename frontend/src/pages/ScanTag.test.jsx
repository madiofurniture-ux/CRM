import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ScanTag from "./ScanTag";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("@/context/AuthContext", () => ({ useAuth: jest.fn() }));
jest.mock("react-router-dom", () => ({
  useParams: () => ({ code: "MF-0644" }),
  Navigate: ({ to }) => <div data-testid="went" data-to={to} />,
  Link: ({ to, children }) => <a href={to}>{children}</a>,
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); window.localStorage.clear(); });
const $ = (sel) => document.querySelector(sel);
const as = (grants) => useAuth.mockReturnValue({ canAccess: (p) => grants.includes(p) });

async function mount() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<ScanTag />); });
  await act(async () => {});
}

test("sales staff go straight to Store Walk with the product added", async () => {
  as(["quotes"]);
  await mount();
  expect(api.get).not.toHaveBeenCalled();
  expect($("[data-testid=went]").dataset.to).toBe("/quotes/walk?add=MF-0644");
});

test("store staff open the stock item", async () => {
  as(["inventory"]);
  api.get.mockResolvedValue({ data: { id: "i-1", sku: "MF-0644" } });
  await mount();
  expect(api.get.mock.calls[0][0]).toBe("/inventory/by-code?code=MF-0644");
  expect($("[data-testid=went]").dataset.to).toBe("/inventory/i-1");
});

test("store staff are told when no stock item has the code", async () => {
  as(["inventory"]);
  api.get.mockRejectedValue({ response: { status: 404 } });
  await mount();
  expect($("[data-testid=scan-missing]").textContent).toContain("MF-0644");
});

test("someone who does both picks, and can keep the choice on this phone", async () => {
  as(["quotes", "inventory"]);
  api.get.mockResolvedValue({ data: { id: "i-1" } });
  await mount();
  expect($("[data-testid=scan-choose]")).not.toBeNull();
  await act(async () => { $("[data-testid=scan-remember]").click(); });
  await act(async () => { $("[data-testid=scan-open-item]").click(); });
  expect($("[data-testid=went]").dataset.to).toBe("/inventory/i-1");
  expect(window.localStorage.getItem("madio.scanTarget")).toBe("stock");
});
