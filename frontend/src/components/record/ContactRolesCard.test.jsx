import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ContactRolesCard from "./ContactRolesCard";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), delete: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }), { virtual: true });
jest.mock("@/components/record/RecordPage", () => ({
  RelatedCard: ({ title, count, action, children, testid }) => <div data-testid={testid}>{title} ({count}){action}{children}</div>,
}));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const ROWS = {
  contacts: [
    { id: "c1", name: "ZZ Meera", phone: "9000000401", role: "Customer", kind: "primary" },
    { id: "c2", name: "ZZ Arun", phone: "9000000403", role: "Architect", kind: "architect" },
    { id: "c3", name: "ZZ Engineer", phone: "9000000407", role: "Site engineer", kind: "record", removable: true },
  ],
  can_view: true, can_add: true,
};

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

test("lists the record's contacts, each opening their Contact page, and takes one off", async () => {
  api.get.mockResolvedValue({ data: ROWS });
  api.delete.mockResolvedValue({ data: { ...ROWS, contacts: ROWS.contacts.slice(0, 2) } });
  await act(async () => root.render(<ContactRolesCard entity="quote" id="q1" testid="qc" />));
  await flush();
  expect(api.get).toHaveBeenCalledWith("/records/quote/q1/contact-roles", { skipCache: true });
  const links = [...el.querySelectorAll("[data-testid=qc-row]")].map((a) => a.getAttribute("href"));
  expect(links).toEqual(["/contacts/c1", "/contacts/c2", "/contacts/c3"]);
  expect(el.querySelectorAll("[data-testid=qc-remove]")).toHaveLength(1);       // only people added to this record
  await act(async () => el.querySelector("[data-testid=qc-remove]").click());
  await flush();
  expect(api.delete).toHaveBeenCalledWith("/records/quote/q1/contact-roles/c3");
  expect(el.querySelectorAll("[data-testid=qc-row]")).toHaveLength(2);
});

test("shows nothing to someone whose Role doesn't open Contacts", async () => {
  api.get.mockResolvedValue({ data: { contacts: [], can_view: false } });
  await act(async () => root.render(<ContactRolesCard entity="lead" id="l1" testid="lc" />));
  await flush();
  expect(el.querySelector("[data-testid=lc]")).toBeNull();
});
