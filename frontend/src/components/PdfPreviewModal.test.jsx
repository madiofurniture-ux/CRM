import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PdfPreviewModal from "./PdfPreviewModal";
import { StockSplit } from "./ProductPicker";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("@/lib/pdf", () => ({ downloadFile: jest.fn() }));
jest.mock("@/lib/pdfjs", () => ({ loadPdfJs: jest.fn(() => Promise.reject(new Error("no pdfjs"))) }));
jest.mock("@/hooks/useFocusTrap", () => () => ({ current: null }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
const mockCanDo = jest.fn();
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: mockCanDo }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
beforeEach(() => {
  mockCanDo.mockReturnValue(true);
  global.URL.createObjectURL = jest.fn(() => "blob:x");
  global.URL.revokeObjectURL = jest.fn();
  global.fetch = jest.fn(() => Promise.resolve({ blob: () => Promise.resolve(new Blob(["%PDF"], { type: "application/pdf" })) }));
});
afterEach(() => {
  if (root) act(() => root.unmount());
  document.body.innerHTML = "";
  root = undefined;
  jest.clearAllMocks();
});
const $ = (s) => document.querySelector(s);
const mount = async (el) => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => {});
};
const saveTo = { entity_type: "quote", entity_id: "q1", category: "Quotation" };

test("Save to attachments posts the PDF to the record's documents", async () => {
  api.get.mockResolvedValue({ data: new Blob(["%PDF"]) });
  api.post.mockResolvedValue({ data: { id: "d1" } });
  const onSaved = jest.fn();
  await mount(<PdfPreviewModal path="/quotes/q1/pdf" filename="Quotation Q-1" saveTo={saveTo} onSaved={onSaved} onClose={() => {}} />);
  await act(async () => { $("[data-testid=pdf-preview-save]").click(); });
  const [url, form] = api.post.mock.calls[0];
  expect(url).toBe("/documents");
  expect(form.get("entity_type")).toBe("quote");
  expect(form.get("entity_id")).toBe("q1");
  expect(form.get("category")).toBe("Quotation");
  expect(form.get("file").name).toMatch(/^Quotation Q-1 \d{4}-\d{2}-\d{2}\.pdf$/);
  expect(onSaved).toHaveBeenCalled();
});

test("the button is absent without a record to save to, or without the documents grant", async () => {
  api.get.mockResolvedValue({ data: new Blob(["%PDF"]) });
  await mount(<PdfPreviewModal path="/x.pdf" filename="X" onClose={() => {}} />);
  expect($("[data-testid=pdf-preview-save]")).toBeNull();
  act(() => root.unmount());
  mockCanDo.mockReturnValue(false);
  await mount(<PdfPreviewModal path="/x.pdf" filename="X" saveTo={saveTo} onClose={() => {}} />);
  expect($("[data-testid=pdf-preview-save]")).toBeNull();
});

test("a MAP line shows 'Available option', never a stock warning", async () => {
  await mount(<StockSplit option split={{ available: 0, from_stock: 0, to_order: 911 }} testId="chip" />);
  expect($("[data-testid=chip]").textContent).toBe("Available option");
  act(() => root.unmount());
  await mount(<StockSplit split={{ available: 0, from_stock: 0, to_order: 911 }} testId="chip" />);
  expect($("[data-testid=chip]").textContent).toContain("Not in stock");
  act(() => root.unmount());
  await mount(<StockSplit split={{ available: 2, from_stock: 2, to_order: 1 }} testId="chip" />);
  expect($("[data-testid=chip]").textContent).toBe("Only 2 free · lower by 1");
});
