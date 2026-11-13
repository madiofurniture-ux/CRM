import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AccessPanel from "./AccessPanel";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const person = (id, username, extra = {}) => ({ id, username, name: `ZZ ${username}`, admin: false, active: true, role_id: "", role_name: "",
  team: "", opens: [], problems: [], notes: [], ...extra });
const REVIEW = { with_problems: 1, roles: [], people: [
  person("u1", "tech", { problems: ["No Role given. This person can sign in but open nothing."] }),
  person("u2", "sales", { role_id: "r1", role_name: "ZZ Sales", opens: [{ module: "leads", actions: ["view"], scope: "own" }] }),
  person("u3", "boss", { admin: true }),
] };

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);
const mount = async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.includes("backups") ? [] : REVIEW }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<AccessPanel roleId="r2" roleName="ZZ Tech team" />); });
};

test("a Role is given to the people ticked, and administrators are not offered", async () => {
  await mount();
  expect($("[data-testid=role-give-boss]")).toBeNull();
  expect($("[data-testid=role-give-apply]").disabled).toBe(true);
  await act(async () => { $("[data-testid=role-give-tech]").click(); });
  api.post.mockResolvedValueOnce({ data: { changed: 1 } });
  await act(async () => { $("[data-testid=role-give-apply]").click(); });
  expect(api.post).toHaveBeenCalledWith("/admin/access/assign", { user_ids: ["u1"], role_id: "r2" });
});

test("each person's access is spelt out, with what stands in the way", async () => {
  await mount();
  expect($("[data-testid=access-person-tech]").textContent).toContain("open nothing");
  expect($("[data-testid=access-person-sales]").textContent).toContain("leads (view; own)");
  await act(async () => { $("[data-testid=access-only-problems]").click(); });
  expect($("[data-testid=access-person-sales]")).toBeNull();
});

test("a backup is made on request", async () => {
  await mount();
  api.post.mockResolvedValueOnce({ data: {} });
  await act(async () => { $("[data-testid=access-backup-make]").click(); });
  expect(api.post).toHaveBeenCalledWith("/admin/access/backups", { reason: "Made by hand" });
});
