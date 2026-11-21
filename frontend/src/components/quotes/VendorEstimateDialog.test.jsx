import React, { act } from "react";
import { createRoot } from "react-dom/client";
import VendorEstimateDialog from "./VendorEstimateDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), warning: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const EST = {
  vendor_name: "ALDOOR", file_name: "estimate.xlsx", width_mm: 4832, height_mm: 2785, gst_pct: 18, alternatives: true,
  notes: ["Transportation — Included"],
  rows: [
    { id: "a", option: "1", description: "40 mm Super Slim – Two Track", w: 4832, h: 2785, qty: 1, rate: 2150, vendor_sft: 144.85, basic: 311427.5 },
    { id: "b", option: "2", description: "40 mm Super Slim – Four Track", w: 4832, h: 2785, qty: 1, rate: 2550, vendor_sft: 144.85, basic: 369367.5 },
  ],
};

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);
const type = async (sel, value) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call($(sel), value);
    $(sel).dispatchEvent(new Event("input", { bubbles: true }));
  });
};

const mount = async (onDone = jest.fn()) => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root.render(<VendorEstimateDialog quoteId="q1" defaultMarkup={1.5} range={[1.4, 1.8]} onClose={jest.fn()} onDone={onDone} />);
  });
  api.post.mockResolvedValueOnce({ data: EST });
  const input = $("[data-testid=vendor-estimate-input]");
  Object.defineProperty(input, "files", { value: [new File(["x"], "estimate.xlsx")], configurable: true });
  await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
};

test("reads the estimate, ticks only the first alternative and prices at MFG × markup on 90,000 sft", async () => {
  await mount();
  expect(api.post.mock.calls[0][0]).toBe("/quotes/q1/vendor-estimate/read");
  expect($("[data-testid=vendor-estimate-pick-0]").checked).toBe(true);
  expect($("[data-testid=vendor-estimate-pick-1]").checked).toBe(false);
  expect($("[data-testid=vendor-estimate-markup]").value).toBe("1.5");
  // 4832 × 2785 / 90,000 = 149.52 sft × (2150 × 1.5 = 3,225)
  expect($("[data-testid=vendor-estimate-amount-0]").textContent.replace(/[^\d.]/g, "")).toBe(String(Math.round(4832 * 2785 / 90000 * 3225)));
  expect($("[data-testid=vendor-estimate-alternatives]").textContent).toContain("alternatives");

  api.post.mockResolvedValueOnce({ data: { lines: [{}], warning: "" } });
  await type("[data-testid=vendor-estimate-row-markup-0]", "1.7");
  await act(async () => { $("[data-testid=vendor-estimate-apply]").click(); });
  const [url, body] = api.post.mock.calls[1];
  expect(url).toBe("/quotes/q1/vendor-estimate/apply");
  expect(body).toMatchObject({ row_ids: ["a"], markup: 1.5 });
  expect(body.estimate.rows[0]).toMatchObject({ id: "a", rate: 2150, markup: 1.7 });
  expect(body.estimate.rows[1].markup).toBe(null);
});

test("a markup outside 1.4 – 1.8 can't be sent", async () => {
  await mount();
  await type("[data-testid=vendor-estimate-markup]", "2");
  expect($("[data-testid=vendor-estimate-apply]").disabled).toBe(true);
  await type("[data-testid=vendor-estimate-markup]", "1.6");
  await type("[data-testid=vendor-estimate-row-markup-0]", "1.3");
  expect($("[data-testid=vendor-estimate-apply]").disabled).toBe(true);
  expect(api.post).toHaveBeenCalledTimes(1);
});
