import React, { act } from "react";
import { createRoot } from "react-dom/client";
import NameOnlyCustomer from "./NameOnlyCustomer";

global.IS_REACT_ACT_ENVIRONMENT = true;

let host, root;
const mount = async (props) => {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<NameOnlyCustomer testid="t" {...props} />); });
};
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const type = async (el, value) => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
};
afterEach(() => { act(() => root.unmount()); host.remove(); });

test("enter a customer's name without a phone", async () => {
  const onSave = jest.fn();
  await mount({ onSave });
  await click(host.querySelector('[data-testid="t-open"]'));
  await type(host.querySelector('[data-testid="t-input"]'), "  Mrs   Rao ");
  await click(host.querySelector('[data-testid="t-save"]'));
  expect(onSave).toHaveBeenCalledWith("Mrs Rao");
});

test("shows the name in use, marked as having no phone, and removes it", async () => {
  const onSave = jest.fn();
  await mount({ value: "Mr Reddy", onSave });
  expect(host.querySelector('[data-testid="t"]').textContent).toMatch(/Mr Reddy.*no phone/);
  await click(host.querySelector('[data-testid="t-remove"]'));
  expect(onSave).toHaveBeenCalledWith("");
});

test("read-only boards show the name but no controls", async () => {
  await mount({ value: "Mr Reddy", onSave: jest.fn(), disabled: true });
  expect(host.querySelector('[data-testid="t-remove"]')).toBeNull();
  host.remove(); act(() => root.unmount());
  await mount({ value: "", onSave: jest.fn(), disabled: true });
  expect(host.textContent).toBe("");
});
