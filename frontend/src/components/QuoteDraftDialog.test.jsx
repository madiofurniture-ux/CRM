import React, { act } from "react";
import { createRoot } from "react-dom/client";
import QuoteDraftDialog, { divisionOf } from "./QuoteDraftDialog";
import api from "@/lib/api";

const mockNavigate = jest.fn();
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("react-router-dom", () => ({ useNavigate: () => mockNavigate }));
jest.mock("@/components/ui/Dialog", () => ({ children, footer }) => <div>{children}{footer}</div>);
jest.mock("sonner", () => ({ toast: { error: jest.fn(), success: jest.fn(), warning: jest.fn() } }));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const type = async (el, value) => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value").set;
  await act(async () => { setter.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
};
const render = async (props) => {
  await act(async () => { root.render(<QuoteDraftDialog onClose={jest.fn()} {...props} />); });
};

const DRAFT = {
  division: "Furniture", customer: "ZZ From Notes", phone: "", note: "", questions: [], dw_pricing: false,
  lines: [{ description: "grey sofa", qty: 1, sku: "ZZ-S1", item_name: "ZZ Sofa", price_auto: true, rate: 90000, mrp: 90000,
            status: "matched", options: [{ sku: "ZZ-S1", name: "ZZ Sofa", mrp: 90000, available: 4 }] }],
};

beforeEach(() => {
  api.get.mockResolvedValue({ data: { ai: true, divisions: ["Furniture", "MAP", "D&W"] } });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(() => { act(() => root.unmount()); host.remove(); jest.clearAllMocks(); });

test("divisionOf maps the names the CRM uses", () => {
  expect(divisionOf("Madio Architectural Plasters")).toBe("MAP");
  expect(divisionOf("Doors & Windows")).toBe("D&W");
  expect(divisionOf("")).toBe("Furniture");
});

test("nothing is saved until the rep presses Create, and the lead's customer is kept", async () => {
  api.post.mockImplementation((url) => Promise.resolve(url === "/quote-drafts/read"
    ? { data: DRAFT }
    : { data: { ok: true, quote_id: "q1", quote_no: "Q-1", link: "/quotes/ws/q1", lines_added: 1, lines_failed: [] } }));
  await render({ lead: { id: "L1", name: "ZZ Lead Name", phone: "9000000001", division: "Furniture" } });
  await type(q("qd-text"), "a grey 3 seater sofa");
  await click(q("qd-read"));
  expect(api.post).toHaveBeenCalledWith("/quote-drafts/read", expect.objectContaining({ text: "a grey 3 seater sofa", division: "Furniture" }));
  expect(api.post).toHaveBeenCalledTimes(1);
  expect(q("qd-draft")).not.toBeNull();
  expect(host.querySelectorAll('[data-testid="qd-line"]').length).toBe(1);
  await click(q("qd-create"));
  const body = api.post.mock.calls[1][1].draft;
  expect(api.post.mock.calls[1][0]).toBe("/quote-drafts/create");
  expect(body.customer).toBe("ZZ Lead Name");
  expect(body.lead_id).toBe("L1");
  expect(mockNavigate).toHaveBeenCalledWith("/quotes/ws/q1");
});

test("Make draft stays off when the AI isn't set up", async () => {
  api.get.mockResolvedValue({ data: { ai: false } });
  await render({});
  await type(q("qd-text"), "two windows");
  expect(q("qd-read").disabled).toBe(true);
});
