import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import AskMadio from "./AskMadio";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "ZZ Staff" } }) }));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const type = async (el, value) => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value").set;
  await act(async () => { setter.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
};
beforeEach(async () => {
  window.HTMLElement.prototype.scrollIntoView = jest.fn();
  api.get.mockResolvedValue({ data: { ai: true, suggestions: ["My follow-ups today"] } });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<MemoryRouter initialEntries={["/leads/abc123"]}><AskMadio /></MemoryRouter>); });
});
afterEach(() => { act(() => root.unmount()); host.remove(); jest.clearAllMocks(); });

test("asks with the screen it is on and saves a proposed record only on Confirm", async () => {
  api.post.mockImplementation((url) => Promise.resolve(url === "/assistant/ask"
    ? { data: { reply: "I've put ZZ Priya on the card.", cards: [], actions: [
      { key: "k1", entity: "visitor", op: "create", title: "ZZ Priya", fields: { name: "ZZ Priya", phone: "9000000001" } }] } }
    : { data: { ok: true, card: { link: "/visitors" } } }));
  await click(q("ask-madio-btn"));
  expect(q("ask-madio")).not.toBeNull();
  await type(q("ask-madio-input"), "Add walk-in ZZ Priya 9000000001");
  await click(q("ask-madio-send"));
  expect(api.post).toHaveBeenCalledWith("/assistant/ask", expect.objectContaining({ message: "Add walk-in ZZ Priya 9000000001", page: "/leads/abc123" }));
  expect(api.post).toHaveBeenCalledTimes(1);                 // nothing saved yet
  expect(q("ask-action")).not.toBeNull();
  await click(q("ask-action-confirm"));
  expect(api.post).toHaveBeenLastCalledWith("/assistant/apply", {
    action: { entity: "visitor", op: "create", id: undefined, fields: { name: "ZZ Priya", phone: "9000000001" } }, confirm_new_lead: false });
  expect(q("ask-action-saved")).not.toBeNull();
});

test("a cancelled card is never saved", async () => {
  api.post.mockResolvedValue({ data: { reply: "Card below.", cards: [], actions: [
    { key: "k2", entity: "task", op: "create", title: "Call", fields: { title: "Call ZZ" } }] } });
  await click(q("ask-madio-btn"));
  await type(q("ask-madio-input"), "remind me to call ZZ");
  await click(q("ask-madio-send"));
  await click(q("ask-action-cancel"));
  expect(api.post).toHaveBeenCalledTimes(1);
  expect(q("ask-action")).toBeNull();
});
