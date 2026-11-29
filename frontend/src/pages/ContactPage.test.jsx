import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ContactPage from "./ContactPage";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
const mockNav = jest.fn();
jest.mock("react-router-dom", () => ({
  Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a>,
  useNavigate: () => mockNav, useParams: () => ({ id: "c1" }),
}), { virtual: true });
// The record layout is drawn flat: every tab's content and the side column at once.
jest.mock("@/components/record/RecordPage", () => ({
  __esModule: true,
  default: ({ title, highlights = [], actions, tabs = [], side, error, loading }) => (error ? <div data-testid="rp-error">{error}</div> : loading ? null : (
    <div>
      <h1>{title}</h1>
      {highlights.map((h) => <div key={h.label} data-testid={h.testid}>{h.label}: {h.value}</div>)}
      <div>{actions}</div>
      {tabs.map((t) => <section key={t.id} data-testid={`tab-${t.id}`}>{t.content}</section>)}
      <aside>{side}</aside>
    </div>)),
  RelatedCard: ({ title, children, testid }) => <div data-testid={testid}>{title}{children}</div>,
  RelatedRecords: ({ kind, rows, testid }) => <div data-testid={testid}>{kind}:{rows.length}</div>,
  DetailSection: ({ title, fields = [], children }) => <div>{title}{fields.filter(Boolean).map((f) => <span key={f.label}>{f.label}={f.value}</span>)}{children}</div>,
}));
jest.mock("@/components/ContextRecords", () => ({
  GROUPS: new Proxy({}, { get: (_, k) => ({ label: String(k) }) }),
  RecordList: ({ kind, rows }) => <div data-testid={`list-${kind}`}>{rows.length}</div>,
  Timeline: () => <div data-testid="timeline" />,
}));
jest.mock("@/components/Topbar", () => () => null);
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/components/PersonProfilePanel", () => ({ kind, id }) => <div data-testid="profile-mock">{kind}:{id}</div>);
jest.mock("@/components/StaffPicker", () => ({ value, onChange }) => (
  <input data-testid="staff-mock" value={value} onChange={(e) => onChange(e.target.value, { id: "s1" })} />));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), warning: jest.fn() } }));
const mockCanDo = jest.fn(() => true);
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: mockCanDo, user: { id: "u1", role: "user" } }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
beforeEach(() => { mockCanDo.mockReturnValue(true); });
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<ContactPage />); });
  await act(async () => {});
};
const CONTEXT = {
  contact: { id: "c1", name: "ZZ Anita Rao", phone: "9000000102", company: "ZZ Interiors", roles: ["customer"],
    links: { customer: { id: "c1", public_id: "p1", code: "C-0007", stage: "Prospect", division: "MAP" } } },
  records: { leads: [{ id: "L1" }], quotes: [{ id: "Q1" }, { id: "Q2" }], visitors: [{ id: "V1" }] },
  totals: { leads: 1, quotes: 2 }, timeline: [],
};

test("the record page shows the person, their roles and related lists, and adds a role", async () => {
  api.get.mockResolvedValue({ data: CONTEXT });
  await mount();
  expect(api.get).toHaveBeenCalledWith("/contacts/c1/context", { skipCache: true });
  expect($("h1").textContent).toBe("ZZ Anita Rao");
  expect($("[data-testid=contact-link-customer]").getAttribute("href")).toBe("/customers/p1");
  expect($("[data-testid=contact-side-quotes]").textContent).toBe("quotes:2");
  expect($("[data-testid=contact-side-walkins]").textContent).toBe("visitors:1");
  expect($("[data-testid=list-leads]").textContent).toBe("1");
  expect($("[data-testid=add-role-customer]")).toBeNull();                      // already a customer
  api.post.mockResolvedValue({ data: {} });
  await act(async () => { $("[data-testid=add-role-architect]").click(); });
  await act(async () => { $("[data-testid=add-role-save]").click(); });
  expect(api.post).toHaveBeenCalledWith("/contacts/c1/roles", expect.objectContaining({ role: "architect", type: "Architect" }));
  expect(api.get).toHaveBeenCalledTimes(2);                                      // reloaded after the role was added
});

test("an architect's own details are edited on the page through the Architects record", async () => {
  api.get.mockResolvedValue({ data: { ...CONTEXT, records: {}, contact: { id: "c1", name: "ZZ Arch", roles: ["architect"],
    links: { architect: { id: "a1", type: "Architect", firm: "ZZ F", assigned_to: "", last_contact: "", visited: false, remarks: "" } } } } });
  await mount();
  expect($("[data-testid=profile-mock]").textContent).toBe("architect:a1");
  expect($("[data-testid=contact-side-architect]").getAttribute("href")).toBe("/architects/a1");
  api.put.mockResolvedValue({ data: {} });
  const sel = $("[data-testid=contact-role-architect] select");
  await act(async () => { sel.value = "Designer"; sel.dispatchEvent(new Event("change", { bubbles: true })); });
  await act(async () => { $("[data-testid=contact-architect-save]").click(); });
  expect(api.put).toHaveBeenCalledWith("/architects/a1", expect.objectContaining({ type: "Designer" }));
});

test("a merged or deleted contact says so", async () => {
  api.get.mockRejectedValue({ response: { status: 404 } });
  await mount();
  expect($("[data-testid=rp-error]").textContent).toContain("doesn't exist");
});

test("related contacts: other people on the customer, who this person is related to, and adding one", async () => {
  api.get.mockResolvedValue({ data: { ...CONTEXT,
    related_contacts: [{ id: "k2", name: "ZZ Sita", role: "Wife", phone: "9000000202", type: "customer" }],
    related_to: [{ type: "architect", id: "a9", name: "ZZ Arun", firm: "ZZ Studio", contact_id: "k9", role: "Other contact" }] } });
  await mount();
  const rel = $("[data-testid=contact-related-contacts]");
  expect(rel.textContent).toContain("ZZ Sita");
  expect(rel.querySelector("a").getAttribute("href")).toBe("/contacts/k2");
  expect($("[data-testid=contact-related-to] a").getAttribute("href")).toBe("/contacts/k9");
  expect($("[data-testid=contact-side-related]").textContent).toContain("ZZ Arun");
  await act(async () => { $("[data-testid=contact-add-related]").click(); });
  const input = $("[data-testid=contact-name]");
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(input, "ZZ Son"); input.dispatchEvent(new Event("input", { bubbles: true })); });
  const role = $("[data-testid=contact-relation-role]");
  await act(async () => { setter.call(role, "Son"); role.dispatchEvent(new Event("input", { bubbles: true })); });
  expect($("[data-testid=contact-new-roles]")).toBeNull();                       // a related person isn't made a customer here
  api.post.mockResolvedValue({ data: { id: "k3" } });
  const save = [...document.querySelectorAll("button")].find((b) => /save|add/i.test(b.textContent) && b.closest("[role=dialog]") && !/role/i.test(b.textContent));
  await act(async () => { save.click(); });
  expect(api.post).toHaveBeenCalledWith("/contacts", expect.objectContaining({
    name: "ZZ Son", related_to: { type: "customer", id: "c1", role: "Son" } }));
});
