import React, { act } from "react";
import { createRoot } from "react-dom/client";
import WebEnquirySettings, { fullAddress } from "./WebEnquirySettings";
import api from "@/lib/api";

// Website enquiries into leads (docs/WEB_ENQUIRIES.md): the admin card in Business Settings.
jest.mock("@/lib/api", () => ({ __esModule: true, API: "https://api.example.test/api",
  default: { get: jest.fn(), put: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisions: [{ id: "d1", slug: "Furniture" }] }) }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const S = { enabled: true, assign_to: "", default_division: "", token: "abc", path: "/api/public/web-enquiry/abc", received: 0, last_at: "" };
let root;
beforeEach(() => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/users/directory" ? [{ id: "u1", name: "Asha" }] : S }));
  api.put.mockResolvedValue({ data: { ...S, token: "new", path: "/api/public/web-enquiry/new" } });
});
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<WebEnquirySettings />); });
  await act(async () => {});
};

test("full address uses the API host", () => {
  expect(fullAddress("/api/public/web-enquiry/abc")).toBe("https://api.example.test/api/public/web-enquiry/abc");
  expect(fullAddress("")).toBe("");
});

test("shows the address and makes a new one", async () => {
  await mount();
  expect($("[data-testid=web-enquiry-address]").value).toBe("https://api.example.test/api/public/web-enquiry/abc");
  await act(async () => { $("[data-testid=web-enquiry-new-key]").click(); });
  expect(api.put).toHaveBeenCalledWith("/web-enquiries/settings",
    { enabled: true, assign_to: "", default_division: "", new_key: true });
  expect($("[data-testid=web-enquiry-address]").value).toMatch(/\/new$/);
});
