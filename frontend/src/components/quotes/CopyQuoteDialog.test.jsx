import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CopyQuoteDialog, { CopiedFrom } from "./CopyQuoteDialog";
import api from "@/lib/api";
import { toast } from "sonner";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/components/CustomerProjectPicker", () => ({
  __esModule: true,
  default: ({ onChange, testid }) => (
    <button type="button" data-testid={testid} onClick={() => onChange({ customer: { id: "C2", name: "ZZ Meera" } })}>pick</button>
  ),
}));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const QUOTE = { id: "Q1", quote_no: "AF-1", customer: "ZZ Ravi", division: "Furniture" };
let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
async function render(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
}

test("copies for the same customer with an empty body and hands back the new quotation", async () => {
  const onCopied = jest.fn(); const onClose = jest.fn();
  api.post.mockResolvedValue({ data: { id: "Q9", quote_no: "AF-9" } });
  await render(<CopyQuoteDialog quote={QUOTE} onCopied={onCopied} onClose={onClose} />);
  expect($("[data-testid=quote-copy-customer]")).toBeNull();
  await act(async () => { $("[data-testid=quote-copy-save]").click(); });
  expect(api.post).toHaveBeenCalledWith("/quotes/Q1/copy", {});
  expect(onCopied).toHaveBeenCalledWith({ id: "Q9", quote_no: "AF-9" });
  expect(onClose).toHaveBeenCalled();
  expect(toast.success).toHaveBeenCalledWith("New quotation AF-9 is ready");
});

test("for another customer it waits for a pick, then sends that customer", async () => {
  api.post.mockResolvedValue({ data: { id: "Q9", quote_no: "AF-9" } });
  await render(<CopyQuoteDialog quote={QUOTE} onCopied={jest.fn()} onClose={jest.fn()} />);
  await act(async () => { $("[data-testid=quote-copy-other]").click(); });
  expect($("[data-testid=quote-copy-save]").disabled).toBe(true);
  expect($("[data-testid=quote-copy-dialog]").textContent).toContain("GST follows their card");
  await act(async () => { $("[data-testid=quote-copy-customer]").click(); });
  await act(async () => { $("[data-testid=quote-copy-save]").click(); });
  expect(api.post).toHaveBeenCalledWith("/quotes/Q1/copy", { customer_id: "C2" });
});

test("a refusal (say, not enough stock) shows the server's words and keeps the dialog open", async () => {
  const onClose = jest.fn();
  api.post.mockRejectedValue({ response: { data: { detail: "Not enough stock: Teak chair (CH-1): 4 asked, only 3 free to sell." } } });
  await render(<CopyQuoteDialog quote={QUOTE} onCopied={jest.fn()} onClose={onClose} />);
  await act(async () => { $("[data-testid=quote-copy-save]").click(); });
  expect(toast.error).toHaveBeenCalledWith(expect.stringContaining("Not enough stock"));
  expect(onClose).not.toHaveBeenCalled();
});

test("Copied from links the original when it can be opened, else shows only its number", async () => {
  await render(<CopiedFrom from={{ id: "", quote_no: "AF-0", customer: "" }} />);
  expect($("[data-testid=quote-copied-from]").textContent).toBe("AF-0");
  expect($("[data-testid=quote-copied-from] a")).toBeNull();
});
