import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PasswordForm from "@/components/auth/PasswordForm";

const mockSetPassword = jest.fn();
let mockPending = true;
jest.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ setPassword: mockSetPassword, hasPendingSecret: () => mockPending }),
}));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const render = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const byId = (id) => host.querySelector(`[data-testid="${id}"]`);
const type = (id, v) => act(() => {
  const input = byId(id);
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, v);
  input.dispatchEvent(new Event("input", { bubbles: true }));
});
const submit = () => act(async () => { byId("pw-submit").dispatchEvent(new MouseEvent("click", { bubbles: true })); });

beforeEach(() => { mockSetPassword.mockReset().mockResolvedValue({ name: "A" }); mockPending = true; });
afterEach(() => { act(() => root.unmount()); host.remove(); });

test("right after a PIN sign-in it asks only for the new password, twice", async () => {
  const done = jest.fn();
  await render(<PasswordForm onDone={done} />);
  expect(byId("pw-current")).toBeNull();
  type("pw-new", "Sofa2026Blue");
  type("pw-again", "Sofa2026Blue");
  await submit();
  expect(mockSetPassword).toHaveBeenCalledWith("Sofa2026Blue", undefined);
  expect(done).toHaveBeenCalled();
});

test("a weak or mistyped password is stopped before it is sent", async () => {
  await render(<PasswordForm />);
  type("pw-new", "short1");
  type("pw-again", "short1");
  await submit();
  expect(byId("pw-error").textContent).toMatch(/10/);
  type("pw-new", "Sofa2026Blue");
  type("pw-again", "Sofa2026Bleu");
  await submit();
  expect(byId("pw-error").textContent).toMatch(/not the same/);
  expect(mockSetPassword).not.toHaveBeenCalled();
});

test("changing a password later asks for the current one", async () => {
  mockPending = false;
  await render(<PasswordForm askCurrent />);
  type("pw-current", "Old2026Pass");
  type("pw-new", "Sofa2026Blue");
  type("pw-again", "Sofa2026Blue");
  await submit();
  expect(mockSetPassword).toHaveBeenCalledWith("Sofa2026Blue", "Old2026Pass");
});

test("the server's refusal is shown", async () => {
  mockSetPassword.mockRejectedValue({ response: { data: { detail: "Don't use your name or username in the password." } } });
  await render(<PasswordForm />);
  type("pw-new", "Ravi2026Blue");
  type("pw-again", "Ravi2026Blue");
  await submit();
  expect(byId("pw-error").textContent).toMatch(/your name/);
});
