import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import LogVisitorShortcut, { LOG_VISITOR_PATH } from "./LogVisitorShortcut";

let mockAuth = null;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => mockAuth }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; mockAuth = null; });
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<MemoryRouter><LogVisitorShortcut /></MemoryRouter>); });
  return document.querySelector("[data-testid=home-log-visitor]");
};

test("opens Visitors with the Log Visitor form for logins that may add a walk-in", async () => {
  mockAuth = { canDo: (m, a) => m === "visitors" && a === "create" };
  const link = await mount();
  expect(link).not.toBeNull();
  expect(link.textContent).toContain("Log Visitor");
  expect(link.getAttribute("href")).toBe(LOG_VISITOR_PATH);
});

test("is hidden from logins without the create grant", async () => {
  mockAuth = { canDo: () => false };
  expect(await mount()).toBeNull();
});

test("is hidden outside the signed-in app", async () => {
  expect(await mount()).toBeNull();
});
