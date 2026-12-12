import React, { act } from "react";
import { createRoot } from "react-dom/client";
import GstDetailsCard from "./GstDetailsCard";
import api from "@/lib/api";
import { toast } from "sonner";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { put: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
jest.mock("@/components/record/RecordPage", () => ({
  RelatedCard: ({ title, action, children, testid }) => <div data-testid={testid}>{title}{action}{children}</div>,
}));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const $ = (s) => el.querySelector(`[data-testid=${s}]`);
const setValue = (node, value) => {
  const proto = node.tagName === "SELECT" ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(node, value);
  node.dispatchEvent(new Event(node.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
};

test("shows the order's GST details with the IGST split", async () => {
  const sale = { id: "S1", gst_type: "Registered", gstin: "27AAPFU0939F1ZV", gst_legal_name: "ZZ Acme LLP", place_of_supply: "Maharashtra", is_igst: true };
  await act(async () => root.render(<GstDetailsCard entity="sale" record={sale} taxTotal={9000} canEdit testid="g" />));
  expect($("g-gstin").textContent).toBe("27AAPFU0939F1ZV");
  expect($("g-pos").textContent).toBe("27-Maharashtra");
  expect($("g-split").textContent).toContain("IGST");
  expect($("g-split").textContent).toContain("9,000");
  expect(el.textContent).toContain("ZZ Acme LLP");
});

test("an unregistered buyer reads as billed in the home state, split CGST + SGST", async () => {
  await act(async () => root.render(<GstDetailsCard entity="quote" record={{ id: "Q1" }} taxTotal={9000} canEdit testid="g" />));
  expect($("g-view").textContent).toContain("Unregistered buyer");
  expect($("g-split").textContent).toContain("CGST");
  expect($("g-split").textContent).toContain("4,500");
});

test("edits a quotation's GST details: the GSTIN fills the place of supply, and only GST fields are sent", async () => {
  api.put.mockResolvedValue({ data: {} });
  const onSaved = jest.fn();
  await act(async () => root.render(<GstDetailsCard entity="quote" record={{ id: "Q1" }} taxTotal={0} canEdit onSaved={onSaved} testid="g" />));
  await act(async () => $("g-edit").click());
  await act(async () => setValue($("g-type"), "Registered"));
  expect($("g-save").disabled).toBe(true);                                       // a Registered buyer needs a GSTIN
  await act(async () => setValue($("g-gstin-input"), "27AAPFU0939F1ZX"));
  expect(el.textContent).toContain("mistyped");
  expect($("g-save").disabled).toBe(true);
  await act(async () => setValue($("g-gstin-input"), "27aapfu0939f1zv"));
  expect($("g-pos-input").value).toBe("Maharashtra");
  expect($("g-save").disabled).toBe(false);
  await act(async () => $("g-save").click());
  expect(api.put).toHaveBeenCalledWith("/quotes/Q1", { gst_type: "Registered", gstin: "27AAPFU0939F1ZV", gst_legal_name: "", place_of_supply: "Maharashtra" });
  expect(toast.success).toHaveBeenCalled();
  expect(onSaved).toHaveBeenCalled();
  expect($("g-form")).toBeNull();
});

test("shows the server's reason when a save is refused and keeps the form open", async () => {
  api.put.mockRejectedValue({ response: { data: { detail: "This quotation became order SO-1." } } });
  await act(async () => root.render(<GstDetailsCard entity="sale" record={{ id: "S1" }} canEdit testid="g" />));
  await act(async () => $("g-edit").click());
  await act(async () => setValue($("g-pos-input"), "Karnataka"));
  await act(async () => $("g-save").click());
  expect(api.put).toHaveBeenCalledWith("/sales/S1", { gst_type: "Unregistered", gstin: "", gst_legal_name: "", place_of_supply: "Karnataka" });
  expect(toast.error).toHaveBeenCalledWith("This quotation became order SO-1.");
  expect($("g-form")).not.toBeNull();
});

test("a converted quotation's GST details are read-only and point to the order", async () => {
  await act(async () => root.render(<GstDetailsCard entity="quote" record={{ id: "Q1", gstin: "27AAPFU0939F1ZV" }} canEdit lockedTo={{ id: "S1", sale_no: "SO-1" }} testid="g" />));
  expect($("g-edit")).toBeNull();
  expect(el.querySelector("a[href='/sales/S1']").textContent).toBe("SO-1");
});

test("no Edit without edit rights", async () => {
  await act(async () => root.render(<GstDetailsCard entity="sale" record={{ id: "S1" }} canEdit={false} testid="g" />));
  expect($("g-edit")).toBeNull();
});
