import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StockSiteCard from "./StockSiteCard";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { put: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; });
const $ = (sel) => document.querySelector(sel);
const SITES = [{ id: "kondapur", name: "Kondapur Showroom", default: true }, { id: "bollaram", name: "Bollaram Godown" }];

async function mount(props) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<StockSiteCard saleId="so1" {...props} />); });
}

test("nothing shows for a company with one site", async () => {
  await mount({ stockSite: null, canEdit: true });
  expect($("[data-testid=so-site]")).toBeNull();
});

test("picking another site saves it and lists what that site lacks", async () => {
  api.put.mockResolvedValue({ data: { site_id: "bollaram", stock_site: {
    site_id: "bollaram", name: "Bollaram Godown", sites: SITES,
    short: [{ sku: "ZZ-TABLE", name: "ZZ table", wanted: 1, there: 0 }] } } });
  await mount({ canEdit: true, stockSite: { site_id: "kondapur", name: "Kondapur Showroom", sites: SITES, short: [] } });
  expect($("[data-testid=so-site-ok]")).not.toBeNull();
  const sel = $("[data-testid=so-site-select]");
  await act(async () => {
    sel.value = "bollaram";
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(api.put).toHaveBeenCalledWith("/sales/so1/site", { site_id: "bollaram" });
  expect($("[data-testid=so-site-select]").value).toBe("bollaram");
  expect($("[data-testid=so-site-short]").textContent).toContain("ZZ table: 1 held for this order, 0 at Bollaram Godown");
});

test("without edit rights the site is shown, not picked", async () => {
  await mount({ canEdit: false, stockSite: { site_id: "bollaram", name: "Bollaram Godown", sites: SITES, short: [] } });
  expect($("[data-testid=so-site-select]")).toBeNull();
  expect($("[data-testid=so-site-name]").textContent).toBe("Bollaram Godown");
});
