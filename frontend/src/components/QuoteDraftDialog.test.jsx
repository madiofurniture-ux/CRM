import React, { act } from "react";
import { createRoot } from "react-dom/client";
import QuoteDraftDialog, { divisionOf, itemView } from "./QuoteDraftDialog";
import api from "@/lib/api";

const mockNavigate = jest.fn();
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), delete: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("react-router-dom", () => ({ useNavigate: () => mockNavigate }));
jest.mock("@/components/ui/Dialog", () => ({ children, footer }) => <div>{children}{footer}</div>);
jest.mock("@/components/ProductPicker", () => ({ onPick, testId }) => (
  <button type="button" data-testid={testId}
          onClick={() => onPick({ sku: "ZZ-L1", name: "ZZ L Sectional", mrp: 150000, available: 2, landing_price: 1, supplier: "ZZ Vendor" })}>pick</button>
));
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

const pickFile = async (el, file) => {
  Object.defineProperty(el, "files", { value: [file], configurable: true });
  await act(async () => { el.dispatchEvent(new Event("change", { bubbles: true })); });
};

test("itemView keeps no landing price or supplier", () => {
  expect(itemView({ sku: "A", name: "B", mrp: 5, landing_price: 1, cost: 2, supplier: "V" })).toEqual({ sku: "A", name: "B", mrp: 5 });
});

test("a photo alone can make a draft, and is sent as a file to the photo route", async () => {
  api.post.mockResolvedValue({ data: { ...DRAFT, from_photo: true } });
  await render({ division: "Furniture" });
  expect(q("qd-read").disabled).toBe(true);
  await pickFile(q("qd-photo-input"), new File(["x"], "sheet.jpg", { type: "image/jpeg" }));
  expect(q("qd-photo-chosen").textContent).toContain("Not saved");
  expect(q("qd-read").disabled).toBe(false);
  await click(q("qd-read"));
  const [url, form] = api.post.mock.calls[0];
  expect(url).toBe("/quote-drafts/read-photo");
  expect(form).toBeInstanceOf(FormData);
  expect(form.get("file").name).toBe("sheet.jpg");
  expect(form.get("division")).toBe("Furniture");
  expect(q("qd-draft")).not.toBeNull();
});

test("a photo over 10 MB is turned away before it is sent", async () => {
  const { toast } = require("sonner");
  await render({});
  const big = new File(["x"], "big.jpg", { type: "image/jpeg" });
  Object.defineProperty(big, "size", { value: 11 * 1024 * 1024 });
  await pickFile(q("qd-photo-input"), big);
  expect(q("qd-photo-chosen")).toBeNull();
  expect(toast.error).toHaveBeenCalled();
});

test("a product found by search replaces the match without its landing price, and the learned change is told", async () => {
  const { toast } = require("sonner");
  const learnedLine = { ...DRAFT.lines[0], ai_pick: "ZZ-S1", learned: true };
  api.post.mockImplementation((url) => Promise.resolve(url === "/quote-drafts/read"
    ? { data: { ...DRAFT, lines: [learnedLine] } }
    : { data: { ok: true, quote_id: "q1", quote_no: "Q-1", lines_added: 1, lines_failed: [], learned: [{ kind: "item", term: "l sofa" }] } }));
  await render({ lead: { id: "L1", name: "ZZ Lead Name" } });
  await type(q("qd-text"), "l sofa");
  await click(q("qd-read"));
  expect(q("qd-learned")).not.toBeNull();
  await click(q("qd-find-0"));
  expect(q("qd-learned")).toBeNull();
  await click(q("qd-create"));
  const line = api.post.mock.calls[1][1].draft.lines[0];
  expect(line.sku).toBe("ZZ-L1");
  expect(line.rate).toBe(150000);
  expect(JSON.stringify(api.post.mock.calls[1][1])).not.toMatch(/landing_price|ZZ Vendor/);
  expect(toast.success.mock.calls[0][0]).toContain("remembered");
});

test("D&W typology and MAP finish come from the CRM's own lists", async () => {
  api.post.mockResolvedValue({ data: { division: "D&W", customer: "", questions: [], dw_pricing: true,
    choices: { typologies: [{ code: "SW2", name: "Sliding 2 track" }, { code: "CW1", name: "Casement" }] },
    lines: [{ description: "sliding window", qty: 2, typology: "", unmatched: ["typology"], status: "needs_price", specs: {} }] } });
  await render({ division: "Doors & Windows" });
  await type(q("qd-text"), "2 sliding windows");
  await click(q("qd-read"));
  const sel = q("qd-typology");
  expect([...sel.options].map((o) => o.value)).toEqual(["", "SW2", "CW1"]);
  await act(async () => { sel.value = "SW2"; sel.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(host.textContent).not.toContain("Not in Master Data");
});

test("learned words list; only an administrator gets the remove button", async () => {
  api.get.mockImplementation((url) => Promise.resolve(url === "/quote-drafts/memory"
    ? { data: { rows: [{ id: "m1", term: "l sofa", label: "ZZ L Sectional", by: "ZZ Rep", count: 2 }], can_remove: false } }
    : { data: { ai: true } }));
  await render({});
  await click(q("qd-memory-toggle"));
  expect(q("qd-memory").textContent).toContain("l sofa");
  expect(host.querySelector('[aria-label="Forget l sofa"]')).toBeNull();
});
