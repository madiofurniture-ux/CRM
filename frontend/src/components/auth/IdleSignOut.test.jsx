import React, { act } from "react";
import { createRoot } from "react-dom/client";
import IdleSignOut from "@/components/auth/IdleSignOut";

const mockLogout = jest.fn();
let mockSession = { shared: true, idle_hours: 1 };
jest.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ user: { id: "u1" }, session: mockSession, logout: mockLogout }),
}));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const mount = async () => {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<IdleSignOut />); });
};

beforeEach(() => { jest.useFakeTimers(); mockLogout.mockReset(); localStorage.clear(); mockSession = { shared: true, idle_hours: 1 }; });
afterEach(() => { act(() => root.unmount()); host.remove(); jest.useRealTimers(); });

test("a shared computer left unused past the limit signs out", async () => {
  await mount();
  localStorage.setItem("madio.lastActivity", String(Date.now() - 2 * 3600 * 1000));
  act(() => { jest.advanceTimersByTime(31000); });
  expect(mockLogout).toHaveBeenCalledWith(expect.stringMatching(/1 hour without use/));
});

test("activity keeps it signed in", async () => {
  await mount();
  act(() => { jest.advanceTimersByTime(31000); });
  window.dispatchEvent(new Event("keydown"));
  act(() => { jest.advanceTimersByTime(31000); });
  expect(mockLogout).not.toHaveBeenCalled();
});

test("a personal device is never timed out here", async () => {
  mockSession = { shared: false, idle_hours: 0 };
  await mount();
  localStorage.setItem("madio.lastActivity", String(Date.now() - 48 * 3600 * 1000));
  act(() => { jest.advanceTimersByTime(60000); });
  expect(mockLogout).not.toHaveBeenCalled();
});
