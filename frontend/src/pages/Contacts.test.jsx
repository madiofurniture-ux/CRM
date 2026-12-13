import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Contacts from "./Contacts";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
const mockNav = jest.fn();
let mockParams = {};
jest.mock("react-router-dom", () => ({
  Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a>,
  useNavigate: () => mockNav, useParams: () => mockParams,
}));
jest.mock("@/components/Topbar", () => ({ onAdd, addLabel }) => (onAdd ? <button data-testid="topbar-add" onClick={onAdd}>{addLabel}</button> : null));
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/components/PersonProfilePanel", () => ({ kind, id }) => <div data-testid="profile-mock">{kind}:{id}</div>);
jest.mock("@/components/StaffPicker", () => ({ value, onChange }) => (
  <input data-testid="staff-mock" value={value} onChange={(e) => onChange(e.target.value, { id: "s1" })} />));
jest.mock("@/components/PicklistSelect", () => ({ value, onChange, testId }) => (
  <input data-testid={testId} value={value} onChange={(e) => onChange(e.target.value)} />));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
const mockCanDo = jest.fn(() => true);
let mockUser = { id: "u1", role: "user" };
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: mockCanDo, user: mockUser }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
beforeEach(() => { jest.useFakeTimers(); mockCanDo.mockReturnValue(true); mockParams = {}; mockUser = { id: "u1", role: "user" }; });
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); jest.useRealTimers(); });
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Contacts />); });
  await act(async () => { jest.advanceTimersByTime(300); });
  await act(async () => {});
};
const CARD = { id: "c1", name: "ZZ Anita Rao", phone: "9000000102", company: "ZZ Interiors", roles: ["customer"],
  links: { customer: { id: "c1", public_id: "p1", code: "C-0007", stage: "Prospect", division: "MAP" } } };

test("lists people with their roles and searches as you type", async () => {
  api.get.mockResolvedValue({ data: [CARD, { id: "c2", name: "ZZ Kiran", roles: [] }] });
  await mount();
  expect($$("[data-testid=contact-row]").map((r) => r.textContent)).toEqual([
    expect.stringContaining("ZZ Anita Rao"), expect.stringContaining("No role yet")]);
  expect($("[data-testid=role-customer]").textContent).toBe("Customer");
  await act(async () => { $("[data-testid=contacts-role-architect]").click(); });
  await act(async () => { jest.advanceTimersByTime(300); });
  expect(api.get).toHaveBeenLastCalledWith("/contacts?role=architect", { skipCache: true });
});

test("a row opens the person's record page", async () => {
  api.get.mockResolvedValue({ data: [CARD] });
  await mount();
  expect($("[data-testid=contact-row-open]").getAttribute("href")).toBe("/contacts/c1");
  await act(async () => { $("[data-testid=contact-row]").click(); });
  expect(mockNav).toHaveBeenCalledWith("/contacts/c1");
});

test("role filters with nobody in them are left out", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/contacts-summary"
    ? { all: 3, customer: 2, architect: 1, vendor: 0, referrer: 0 } : [] }));
  await mount();
  expect($("[data-testid=contacts-role-customer]")).not.toBeNull();
  expect($("[data-testid=contacts-role-vendor]")).toBeNull();
  expect($("[data-testid=contacts-role-referrer]")).toBeNull();
});

test("only an administrator sees the one-time link-up; a Role that can't create sees no New contact", async () => {
  api.get.mockResolvedValue({ data: [] });
  mockCanDo.mockReturnValue(false);
  await mount();
  expect($("[data-testid=contacts-link-existing]")).toBeNull();
  expect($("[data-testid=topbar-add]")).toBeNull();
  act(() => root.unmount());
  mockUser = { id: "a1", role: "admin" };
  mockCanDo.mockReturnValue(true);
  await mount();
  expect($("[data-testid=contacts-link-existing]")).not.toBeNull();
  api.get.mockResolvedValueOnce({ data: { create: 2, link: 3, both: 1, check: [] } });
  await act(async () => { $("[data-testid=contacts-backfill-preview]").click(); });
  expect($("[data-testid=contacts-link-existing]").textContent).toContain("both a customer and an architect");
  api.post.mockResolvedValue({ data: { created: 2, linked: 3, check: [] } });
  await act(async () => { $("[data-testid=contacts-backfill-apply]").click(); });
  expect(api.post).toHaveBeenCalledWith("/contacts-backfill");
});

test("step 2: an administrator checks, runs and can undo giving each person one id", async () => {
  mockUser = { id: "a1", role: "admin" };
  api.get.mockResolvedValue({ data: [] });
  await mount();
  api.get.mockResolvedValueOnce({ data: { cards: 1, architects: 1, people: [{ name: "ZZ Split", architect: true }], check: [],
    last_run: { id: "r1", count: 2 } } });
  await act(async () => { $("[data-testid=contacts-align-preview]").click(); });
  expect($("[data-testid=contacts-one-id]").textContent).toContain("ZZ Split");
  api.post.mockResolvedValueOnce({ data: { moved: 1 } });
  await act(async () => { $("[data-testid=contacts-align-apply]").click(); });
  expect(api.post).toHaveBeenCalledWith("/contacts-align");
  api.get.mockResolvedValueOnce({ data: { cards: 0, architects: 0, people: [], check: [], last_run: { id: "r1", count: 1 } } });
  await act(async () => { $("[data-testid=contacts-align-preview]").click(); });
  expect($("[data-testid=contacts-align-apply]").disabled).toBe(true);
  api.post.mockResolvedValueOnce({ data: { restored: 1 } });
  await act(async () => { $("[data-testid=contacts-align-undo]").click(); });
  expect(api.post).toHaveBeenLastCalledWith("/contacts-align/undo");
});

test("counts per role on the filters, role details on each row, and a new person with their roles in one save", async () => {
  window.history.pushState({}, "", "/contacts?role=customer");
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/contacts-summary"
    ? { all: 3, customer: 2, architect: 1, vendor: 0, referrer: 0 }
    : [{ ...CARD, customer: { code: "C-0007", stage: "Active", division: "MAP", lifetime_value: 250000 } }] }));
  await mount();
  expect($("[data-testid=contacts-role-customer]").textContent).toBe("Customer 2");
  expect(api.get).toHaveBeenCalledWith("/contacts?role=customer", { skipCache: true });
  expect($("[data-testid=contact-row-customer]").textContent).toContain("C-0007 · Active · MAP");
  window.history.pushState({}, "", "/contacts");
  api.post.mockResolvedValue({ data: { id: "n1", name: "ZZ New", roles: ["customer", "architect"] } });
  await act(async () => { $("[data-testid=topbar-add]").click(); });
  const setVal = (el, v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); };
  await act(async () => { setVal($("[data-testid=contact-name]"), "ZZ New"); setVal($("[data-testid=contact-phone]"), "9000000501"); });
  await act(async () => { $("[data-testid=contact-new-customer]").click(); $("[data-testid=contact-new-architect]").click(); });
  await act(async () => { $("[data-testid=contact-save]").click(); });
  expect(api.post).toHaveBeenCalledWith("/contacts", expect.objectContaining({
    name: "ZZ New", roles: [{ role: "customer", division: "Furniture" }, { role: "architect", type: "Architect" }] }));
});


test("ticks customers and changes them to architects at once, with a result per person", async () => {
  const ARCH = { id: "c3", name: "ZZ Already Arch", roles: ["customer", "architect"] };
  api.get.mockResolvedValue({ data: [CARD, { id: "c2", name: "ZZ Kiran", roles: [] }, ARCH] });
  await mount();
  // only a customer who isn't an architect yet can be ticked
  expect($$("[data-testid=contact-row-select]")).toHaveLength(1);
  expect($("[data-testid=contacts-bulk-bar]")).toBeNull();
  await act(async () => { $("[data-testid=contacts-select-all]").click(); });
  expect($("[data-testid=contacts-bulk-bar]").textContent).toContain("1 selected");
  await act(async () => { $("[data-testid=contacts-bulk-architect]").click(); });
  expect($("[data-testid=bcta-names]").textContent).toContain("ZZ Anita Rao");
  api.post.mockResolvedValueOnce({ data: { changed: 1, skipped: 0, failed: 0, can_open_architect: true,
    results: [{ kind: "contact", id: "c1", name: "ZZ Anita Rao", status: "changed", architect_id: "a9", message: "New architect record" }] } });
  await act(async () => { $("[data-testid=bcta-save]").click(); });
  expect(api.post).toHaveBeenCalledWith("/contacts-bulk/change-to-architect", { type: "Architect", note: "", contact_ids: ["c1"] });
  expect($("[data-testid=bcta-count-changed]").textContent).toContain("1");
  expect($("[data-testid=bcta-row]").textContent).toContain("New architect record");
});

test("no tick boxes for a Role that can't edit contacts", async () => {
  api.get.mockResolvedValue({ data: [CARD] });
  mockCanDo.mockReturnValue(false);
  await mount();
  expect($("[data-testid=contacts-select-all]")).toBeNull();
  expect($("[data-testid=contact-row-select]")).toBeNull();
});
