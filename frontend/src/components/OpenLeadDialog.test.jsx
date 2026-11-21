import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { useOpenLeadCheck, isOpenLeadError } from "./OpenLeadDialog";

global.IS_REACT_ACT_ENVIRONMENT = true;

let host, root, check;
function Harness({ navigate }) {
  const [withCheck, dialog] = useOpenLeadCheck(navigate);
  check = withCheck;
  return <div>{dialog}</div>;
}
const mount = async (navigate) => {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<Harness navigate={navigate} />); });
};
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true })); }); };
afterEach(() => { if (root) act(() => root.unmount()); root = undefined; document.body.innerHTML = ""; });

const conflict = {
  response: { status: 409, data: { detail: { code: "open_lead_exists", message: "Ravi Kumar already has an open lead on this number (Contacted, Furniture).",
    leads: [{ id: "l1", name: "Ravi Kumar", stage: "Contacted", divisions: ["Furniture"], assigned_to: "Kiran", date: "2026-11-01" }] } } },
};

test("only the open-lead 409 is recognised", () => {
  expect(isOpenLeadError(conflict)).toBe(true);
  expect(isOpenLeadError({ response: { status: 400, data: { detail: "Phone is required" } } })).toBe(false);
});

test("saving as a new enquiry sends the save again with confirm_new_lead", async () => {
  await mount();
  const save = jest.fn().mockRejectedValueOnce(conflict).mockResolvedValueOnce({ data: { id: "l2" } });
  let result;
  await act(async () => { check(save).then((r) => { result = r; }); });
  expect(document.body.textContent).toContain("already has an open lead");
  expect(document.body.textContent).toContain("Contacted · Furniture · Kiran");
  await click(document.querySelector("[data-testid=open-lead-confirm]"));
  expect(save).toHaveBeenNthCalledWith(1, {});
  expect(save).toHaveBeenNthCalledWith(2, { confirm_new_lead: true });
  expect(result).toEqual({ data: { id: "l2" } });
  expect(document.querySelector("[data-testid=open-lead-dialog]")).toBeNull();
});

test("opening the existing lead saves nothing and goes there", async () => {
  const navigate = jest.fn();
  await mount(navigate);
  const save = jest.fn().mockRejectedValueOnce(conflict);
  let result = "pending";
  await act(async () => { check(save).then((r) => { result = r; }); });
  await click(document.querySelector("[data-testid=open-lead-l1]"));
  expect(navigate).toHaveBeenCalledWith("/leads/l1");
  expect(save).toHaveBeenCalledTimes(1);
  expect(result).toBeNull();
});

test("any other error is thrown as usual", async () => {
  await mount();
  const err = { response: { status: 400, data: { detail: "Phone is required" } } };
  await expect(check(jest.fn().mockRejectedValueOnce(err))).rejects.toBe(err);
});
