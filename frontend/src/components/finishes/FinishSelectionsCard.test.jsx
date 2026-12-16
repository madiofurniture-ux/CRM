import React, { act } from "react";
import { createRoot } from "react-dom/client";
import FinishSelectionsCard from "./FinishSelectionsCard";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("@/components/record/RecordPage", () => ({
  RelatedCard: ({ title, count, action, children, testid }) => <div data-testid={testid}>{title} ({count}){action}{children}</div>,
}));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
const type = (node, value) => {
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(node, value);
  node.dispatchEvent(new Event("input", { bubbles: true }));
};

test("lists finishes, adds one and records the customer's approval", async () => {
  api.get.mockResolvedValue({ data: [{ id: "s1", shade: "ZZ Ivory", code: "MSL-12", texture: "Venetian", status: "Proposed" }] });
  api.post.mockResolvedValue({ data: {} });
  await act(async () => root.render(<FinishSelectionsCard projectId="P1" testid="fs" />));
  await flush();
  expect(api.get).toHaveBeenCalledWith("/finish-selections?project_id=P1", { skipCache: true });
  expect(el.querySelector("[data-testid=fs-status]").textContent).toBe("Proposed");
  await act(async () => el.querySelector("[data-testid=fs-new]").click());
  await act(async () => type(el.querySelector("[data-testid=fs-shade]"), "ZZ Sand"));
  await act(async () => el.querySelector("[data-testid=fs-save]").click());
  await flush();
  expect(api.post).toHaveBeenCalledWith("/finish-selections", expect.objectContaining({ project_id: "P1", shade: "ZZ Sand" }));
  window.prompt = jest.fn(() => "ZZ Client");
  await act(async () => el.querySelector("[data-testid=fs-approve]").click());
  await flush();
  expect(api.post).toHaveBeenCalledWith("/finish-selections/s1/approve", { approved_by_customer: "ZZ Client" });
});

test("on a walk-in's plaster quotation, finishes are chosen on the quotation and put on its lines", async () => {
  api.get.mockResolvedValue({ data: [{ id: "s2", shade: "ZZ Ivory", status: "Approved", approved_by_customer: "Ravi" }] });
  api.post.mockResolvedValue({ data: { updated: 2, lines: 2 } });
  const onApplied = jest.fn();
  await act(async () => root.render(<FinishSelectionsCard quoteId="Q1" canApply onApplied={onApplied} testid="qf" />));
  await flush();
  expect(api.get).toHaveBeenCalledWith("/finish-selections?quote_id=Q1", { skipCache: true });
  await act(async () => el.querySelector("[data-testid=qf-apply]").click());
  await flush();
  expect(api.post).toHaveBeenCalledWith("/quotes/Q1/finishes/apply", { finish_selection_id: "s2" });
  expect(onApplied).toHaveBeenCalled();
});
