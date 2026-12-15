import React, { act } from "react";
import { createRoot } from "react-dom/client";
import QuoteBuilder from "./QuoteBuilder";
import api from "@/lib/api";

const mockNavigate = jest.fn();
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("react-router-dom", () => ({ useParams: () => ({}), useNavigate: () => mockNavigate }));
let mockAuth = { user: { id: "u1", name: "Priya", role: "admin" }, allowedDivisions: null };
jest.mock("@/context/AuthContext", () => ({ useAuth: () => mockAuth }));
let mockDivisions = [
  { id: "furniture", name: "Madio Furniture", slug: "Furniture" },
  { id: "map", name: "MAP Madio Architectural Plasters", slug: "MAP" },
  { id: "dw", name: "Madio Doors & Windows", slug: "D&W" },
];
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisions: mockDivisions }) }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title, actions }) => <><h1>{title}</h1>{actions}</> }));
jest.mock("@/components/SectionTabs", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/BrandLogo", () => ({ DivisionLogo: ({ division }) => <span data-testid={`logo-${division}`} /> }));
jest.mock("@/components/PdfPreviewModal", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/PicklistSelect", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/NameOnlyCustomer", () => ({
  __esModule: true,
  default: ({ onSave }) => <button data-testid="qb-name-only" onClick={() => onSave("Ravi")}>Name only</button>,
}));
jest.mock("@/components/CustomerProjectPicker", () => ({
  __esModule: true,
  default: ({ onChange, testid }) => (
    <button data-testid={testid} onClick={() => onChange({ customer: { id: "C1", name: "Sohini Builders", phone: "9000000000" } })}>Pick</button>
  ),
}));
jest.mock("sonner", () => ({ toast: { error: jest.fn(), success: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, el;
const mount = async () => {
  api.get.mockResolvedValue({ data: {} });
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  await act(async () => { root.render(<QuoteBuilder />); });
};
const q = (sel) => el.querySelector(sel);
const click = async (node) => { await act(async () => { node.click(); }); };

afterEach(() => {
  act(() => root.unmount());
  el.remove();
  jest.clearAllMocks();
  mockAuth = { user: { id: "u1", name: "Priya", role: "admin" }, allowedDivisions: null };
});

test("offers only the Furniture, MAP and Doors & Windows quotations: no industry templates, no blank quote", async () => {
  await mount();
  const cards = [...el.querySelectorAll("[data-testid^='qb-division-']")];
  expect(cards.map((c) => c.getAttribute("data-testid"))).toEqual(["qb-division-Furniture", "qb-division-MAP", "qb-division-D&W"]);
  expect(el.textContent).toContain("Furniture Quotation");
  expect(el.textContent).toContain("MAP Quotation");
  expect(el.textContent).toContain("Madio Architectural Plasters");
  expect(el.textContent).toContain("Doors & Windows Quotation");
  expect(el.textContent).not.toContain("Interior & Modular Joinery");
  expect(el.textContent).not.toContain("Blank Quote");
  expect(q("[data-testid='qb-blank-quote']")).toBeNull();
  expect(api.get).not.toHaveBeenCalledWith("/quotation-templates");
  // Nothing can start until the customer is chosen.
  expect(cards.every((c) => c.disabled)).toBe(true);
});

test("a division card makes that division's quotation for the chosen customer and opens it in the workspace", async () => {
  api.post.mockResolvedValue({ data: { id: "Q9" } });
  await mount();
  await click(q("[data-testid='qb-new-cpp']"));
  await click(q("[data-testid='qb-division-D&W']"));
  expect(api.post).toHaveBeenCalledTimes(1);
  const [url, body] = api.post.mock.calls[0];
  expect(url).toBe("/quotes");
  expect(body).toMatchObject({ division: "D&W", customer: "Sohini Builders", customer_id: "C1", phone: "9000000000", by_user: "Priya" });
  expect(body.template_id).toBeUndefined();
  expect(body.sections).toBeUndefined();
  expect(mockNavigate).toHaveBeenCalledWith("/quotes/ws/Q9", { replace: true });
});

test("a Role limited to some divisions sees only those quotations", async () => {
  mockAuth = { ...mockAuth, user: { id: "u2", name: "Kiran", role: "user" }, allowedDivisions: ["MAP"] };
  await mount();
  const cards = [...el.querySelectorAll("[data-testid^='qb-division-']")];
  expect(cards.map((c) => c.getAttribute("data-testid"))).toEqual(["qb-division-MAP"]);
});
