import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SiteVisitsCard from "./SiteVisitsCard";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }), { virtual: true });
jest.mock("@/components/record/RecordPage", () => ({
  RelatedCard: ({ title, count, action, children, testid }) => <div data-testid={testid}>{title} ({count}){action}{children}</div>,
}));
jest.mock("@/components/StaffPicker", () => ({ __esModule: true,
  default: ({ onChange, testId }) => <button data-testid={testId} onClick={() => onChange("ZZ Fitter", { id: "f1" })}>crew</button> }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
const type = (node, value) => {
  const setter = Object.getOwnPropertyDescriptor(node.constructor.prototype, "value").set;
  setter.call(node, value);
  node.dispatchEvent(new Event(node.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
};

test("plans a Madio Architectural Plasters application visit on the project", async () => {
  api.get.mockResolvedValue({ data: [] });
  api.post.mockResolvedValue({ data: {} });
  await act(async () => root.render(<SiteVisitsCard projectId="P2" division="MAP" testid="pv" />));
  await flush();
  expect(api.get).toHaveBeenCalledWith("/site-visits?project_id=P2", { skipCache: true });
  await act(async () => el.querySelector("[data-testid=pv-new]").click());
  expect(el.querySelector("[data-testid=pv-type]").value).toBe("application");
  await act(async () => type(el.querySelector("[data-testid=pv-when]"), "2026-12-20T10:00"));
  await act(async () => el.querySelector("[data-testid=pv-crew]").click());
  await act(async () => el.querySelector("[data-testid=pv-save]").click());
  await flush();
  expect(api.post).toHaveBeenCalledWith("/site-visits", { project_id: "P2", type: "application",
    scheduled_at: "2026-12-20T10:00", crew: ["f1"] });
});
