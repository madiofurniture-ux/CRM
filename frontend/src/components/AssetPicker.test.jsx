import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AssetPicker from "./AssetPicker";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

test("offers only the ticket's project's installed items and reports the pick", async () => {
  api.get.mockResolvedValue({ data: [{ id: "a1", label: "ZZ Window #1 (Living)" }, { id: "a2", label: "ZZ Door" }] });
  const onChange = jest.fn();
  await act(async () => root.render(<AssetPicker projectId="P1" value="" onChange={onChange} testId="ap" />));
  await flush();
  expect(api.get).toHaveBeenCalledWith("/projects/P1/assets", { skipCache: true });
  const sel = el.querySelector("[data-testid=ap]");
  expect([...sel.options].map((o) => o.textContent)).toEqual(["Not about one item", "ZZ Window #1 (Living)", "ZZ Door"]);
  await act(async () => {
    sel.value = "a2";
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(onChange).toHaveBeenCalledWith("a2");
});

test("no project, nothing; a project with none says so", async () => {
  await act(async () => root.render(<AssetPicker projectId="" value="" onChange={() => {}} testId="ap" />));
  expect(el.innerHTML).toBe("");
  expect(api.get).not.toHaveBeenCalled();
  api.get.mockResolvedValue({ data: [] });
  await act(async () => root.render(<AssetPicker projectId="P2" value="" onChange={() => {}} testId="ap" />));
  await flush();
  expect(el.querySelector("[data-testid=ap]").disabled).toBe(true);
  expect(el.textContent).toContain("No installed items recorded");
});
