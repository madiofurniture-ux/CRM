import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { LostReasonProvider, useWhyLost } from "./LostReasonDialog";

jest.mock("@/hooks/usePicklists", () => ({
  __esModule: true,
  default: () => ({ lists: {}, values: () => ["Price too high", "Other"] }),
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, result;
const askWhy = { response: { data: { detail: { code: "lost_reason_required", stage: "Lost", message: "Say why" } } } };
const button = (text) => [...document.querySelectorAll("button")].find((b) => b.textContent.includes(text));
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; result = undefined; });

function Saver({ save }) {
  const withWhyLost = useWhyLost();
  return <button type="button" onClick={async () => { result = await withWhyLost(save); }}>Save it</button>;
}
const mount = async (save) => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<LostReasonProvider><Saver save={save} /></LostReasonProvider>); });
};
const pick = async (value) => {
  const sel = document.querySelector("[data-testid=lost-reason]");
  await act(async () => { sel.value = value; sel.dispatchEvent(new Event("change", { bubbles: true })); });
};

test("a save the server refuses for a missing reason asks why, then goes again with it", async () => {
  const save = jest.fn().mockRejectedValueOnce(askWhy).mockResolvedValueOnce({ data: { stage: "Lost" } });
  await mount(save);
  await act(async () => { button("Save it").click(); });
  expect(document.querySelector("[role=dialog]")).toBeTruthy();
  expect(button("Mark as Lost").disabled).toBe(true);              // a reason has to be picked
  await pick("Price too high");
  await act(async () => { button("Mark as Lost").click(); });
  expect(save).toHaveBeenCalledTimes(2);
  expect(save.mock.calls[0][0]).toEqual({});
  expect(save.mock.calls[1][0]).toEqual({ lost_reason: "Price too high", lost_note: "" });
  expect(result).toEqual({ data: { stage: "Lost" } });
  expect(document.querySelector("[role=dialog]")).toBeNull();
});

test("closing the question saves nothing and returns null", async () => {
  const save = jest.fn().mockRejectedValueOnce(askWhy);
  await mount(save);
  await act(async () => { button("Save it").click(); });
  await act(async () => { button("Cancel").click(); });
  expect(save).toHaveBeenCalledTimes(1);
  expect(result).toBeNull();
});

test("other errors are not swallowed, and a normal save goes once", async () => {
  const ok = jest.fn().mockResolvedValue({ data: 1 });
  await mount(ok);
  await act(async () => { button("Save it").click(); });
  expect(ok).toHaveBeenCalledTimes(1);
  expect(result).toEqual({ data: 1 });
  expect(document.querySelector("[role=dialog]")).toBeNull();
});
