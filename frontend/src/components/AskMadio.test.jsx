import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import AskMadio from "./AskMadio";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => String(d || "") }));
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "ZZ Staff" } }) }));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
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

test("iPhone-style voice: words that never turn final and no end event still get asked", async () => {
  jest.useFakeTimers();
  let made;
  window.webkitSpeechRecognition = function Rec() { made = this; this.start = jest.fn(); this.stop = jest.fn(); this.abort = jest.fn(); };
  api.post.mockResolvedValue({ data: { reply: "Mr Madan needs a 3-seater sofa.", cards: [], actions: [] } });
  try {
    await click(q("ask-madio-btn"));
    await click(q("ask-madio-mic"));
    expect(made.start).toHaveBeenCalled();
    await act(async () => { made.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: "needs of Mr Madan" }], { isFinal: false })] }); });
    expect(q("ask-madio-input").value).toBe("needs of Mr Madan");
    await click(q("ask-madio-mic"));                        // press stop; this browser never fires onend
    await act(async () => { jest.advanceTimersByTime(1600); });
    expect(api.post).toHaveBeenCalledWith("/assistant/ask", expect.objectContaining({ message: "needs of Mr Madan" }));
    expect(q("ask-madio-mic").getAttribute("aria-label")).toBe("Speak");
  } finally {
    delete window.webkitSpeechRecognition;
    jest.useRealTimers();
  }
});

test("voice that hears nothing stops by itself instead of listening forever", async () => {
  jest.useFakeTimers();
  let made;
  window.webkitSpeechRecognition = function Rec() { made = this; this.start = jest.fn(); this.stop = jest.fn(); this.abort = jest.fn(); };
  try {
    await click(q("ask-madio-btn"));
    await click(q("ask-madio-mic"));
    await act(async () => { jest.advanceTimersByTime(10000); });
    expect(made.stop).toHaveBeenCalled();
    expect(q("ask-madio-mic").getAttribute("aria-label")).toBe("Speak");
    expect(document.body.textContent).toContain("didn't catch anything");
    expect(api.post).not.toHaveBeenCalled();
  } finally {
    delete window.webkitSpeechRecognition;
    jest.useRealTimers();
  }
});

test("the panel opens on the page body so phone tab bars and headers can't cover it", async () => {
  await click(q("ask-madio-btn"));
  const panel = document.querySelector('[data-testid="ask-madio"]');
  expect(panel).not.toBeNull();
  expect(host.contains(panel)).toBe(false);
  expect(panel.parentElement).toBe(document.body);
});

test("the phone bar's Ask tab opens this same panel", async () => {
  const { openAskMadio } = require("./AskMadio");
  expect(q("ask-madio")).toBeNull();
  await act(async () => { openAskMadio(); });
  expect(q("ask-madio")).not.toBeNull();
  expect(document.body.querySelectorAll('[data-testid="ask-madio"]').length).toBe(1);
});
