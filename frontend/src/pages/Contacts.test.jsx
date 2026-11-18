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
}), { virtual: true });
jest.mock("@/components/Topbar", () => ({ onAdd, addLabel }) => (onAdd ? <button data-testid="topbar-add" onClick={onAdd}>{addLabel}</button> : null));
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/components/PersonProfilePanel", () => ({ kind, id }) => <div data-testid="profile-mock">{kind}:{id}</div>);
jest.mock("@/components/StaffPicker", () => ({ value, onChange }) => (
  <input data-testid="staff-mock" value={value} onChange={(e) => onChange(e.target.value, { id: "s1" })} />));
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

test("an open contact links to the customer record and adds a role through the contacts API", async () => {
  mockParams = { id: "c1" };
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/contacts/c1" ? CARD : [CARD] }));
  await mount();
  expect($("[data-testid=contact-link-customer]").getAttribute("href")).toBe("/customers/p1");
  expect($("[data-testid=add-role-customer]")).toBeNull();                      // already a customer
  api.post.mockResolvedValue({ data: { ...CARD, roles: ["customer", "architect"] } });
  await act(async () => { $("[data-testid=add-role-architect]").click(); });
  await act(async () => { $("[data-testid=add-role-save]").click(); });
  expect(api.post).toHaveBeenCalledWith("/contacts/c1/roles", expect.objectContaining({ role: "architect", type: "Architect" }));
  expect($("[data-testid=role-architect]")).not.toBeNull();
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

test("an architect's own details are edited on the card through the Architects record", async () => {
  mockParams = { id: "a1" };
  const card = { id: "a1", name: "ZZ Arch", roles: ["architect"], links: { architect: { id: "a1", type: "Architect", firm: "ZZ F" } } };
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/contacts/a1" ? card
    : url === "/architects" ? [{ id: "a1", type: "Architect", assigned_to: "", last_contact: "", visited: false, remarks: "" }]
    : url === "/contacts-summary" ? {} : [card] }));
  await mount();
  await act(async () => {});
  expect($("[data-testid=profile-mock]").textContent).toBe("architect:a1");
  api.put.mockResolvedValue({ data: {} });
  const sel = $("[data-testid=contact-role-architect] select");
  await act(async () => { sel.value = "Designer"; sel.dispatchEvent(new Event("change", { bubbles: true })); });
  await act(async () => { $("[data-testid=contact-architect-save]").click(); });
  expect(api.put).toHaveBeenCalledWith("/architects/a1", expect.objectContaining({ type: "Designer" }));
});
