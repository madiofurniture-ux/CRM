import React, { act } from "react";
import { createRoot } from "react-dom/client";
import LeadAssistant from "./LeadAssistant";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }), { virtual: true });
jest.mock("@/components/Topbar", () => () => null);
jest.mock("@/components/SectionTabs", () => () => null);
const mockCanDo = jest.fn(() => true);
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "Sana Rao" }, canDo: mockCanDo }) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
beforeEach(() => { mockCanDo.mockReturnValue(true); });          // (the test runner resets mocks before each test)
afterEach(() => {
  if (root) act(() => root.unmount());
  document.body.innerHTML = "";
  root = undefined;
  window.webkitSpeechRecognition = undefined;
  window.SpeechRecognition = undefined;
  jest.clearAllMocks();
  mockCanDo.mockReturnValue(true);
});
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const type = (el, v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); };
const mount = async () => {
  api.get.mockResolvedValue({ data: { ai: false } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<LeadAssistant />); });
};
const say = async (text) => {
  await act(async () => { type($("[data-testid=chat-input]"), text); });
  await act(async () => { $("[data-testid=chat-send]").click(); });
};
const reply = (r) => api.post.mockResolvedValueOnce({ data: { cards: [], quick: [], create: false, asking: "", stage: "collecting", extra_done: false, draft: {}, ...r } });

test("it greets by first name and offers three ways to start", async () => {
  await mount();
  expect($("[data-testid=msg-bot]").textContent).toContain("Hi Sana!");
  expect($$("[data-testid=chat-quick] button").map((b) => b.textContent)).toEqual(["New lead", "My follow-ups today", "Help"]);
});

test("each answer goes to the assistant with the lead so far, and a quick reply sends its words", async () => {
  await mount();
  reply({ reply: "What is the customer's name?", asking: "name" });
  await act(async () => { $$("[data-testid=chat-quick] button")[0].click(); });
  expect(api.post).toHaveBeenLastCalledWith("/assistant/chat", { message: "New lead", draft: {}, asking: "", stage: "collecting", extra_done: false, language: "en-IN" });
  reply({ reply: "Got it (Name). What is Anita's mobile number?", asking: "phone", draft: { name: "Anita Rao" }, quick: ["No number yet"] });
  await say("Anita Rao");
  expect(api.post).toHaveBeenLastCalledWith("/assistant/chat", expect.objectContaining({ message: "Anita Rao", asking: "name", draft: {} }));
  reply({ reply: "How did Anita hear about us?", asking: "source", draft: { name: "Anita Rao", phone: "9876501234" } });
  await say("9876501234");
  expect(api.post).toHaveBeenLastCalledWith("/assistant/chat", expect.objectContaining({ asking: "phone", draft: { name: "Anita Rao" } }));
  expect($$("[data-testid=msg-user]").map((m) => m.textContent)).toEqual(["New lead", "Anita Rao", "9876501234"]);
  expect($("[data-testid=chat-input]").value).toBe("");
});

test("when the person confirms the lead is made through the Leads API and the chat starts fresh", async () => {
  await mount();
  const draft = { name: "Anita Rao", phone: "9876501234", source: "Instagram", reference: "Instagram", requirement: "a sofa", division: "Furniture", value: 400000, follow_up_date: "2026-11-20" };
  reply({ reply: "Here's the lead:\n• Name: Anita Rao\n\nShall I create it?", stage: "confirming", draft, extra_done: true, quick: ["Yes, create it", "Change something", "Cancel"] });
  await say("wants a sofa");
  reply({ reply: "Creating the lead…", stage: "confirming", draft, extra_done: true, create: true });
  api.post.mockResolvedValueOnce({ data: { id: "l1", name: "Anita Rao", follow_up_date: "2026-11-20" } });
  await say("yes");
  const [url, body] = api.post.mock.calls[2];
  expect(url).toBe("/leads");
  expect(body).toMatchObject({ name: "Anita Rao", phone: "9876501234", source: "Instagram", reference: "Instagram", division: "Furniture", divisions: ["Furniture"], value: 400000,
    follow_up_date: "2026-11-20", stage: "New", assigned_to: "Sana Rao", check_with_manager: false });
  expect($$("[data-testid=msg-bot]").pop().textContent).toContain("Done: Anita Rao is now a lead, with a follow-up on 2026-11-20");
  expect($("[data-testid=chat-open-leads]")).not.toBeNull();
  reply({ reply: "Okay, a new lead.", asking: "name" });
  await say("new lead");
  expect(api.post).toHaveBeenLastCalledWith("/assistant/chat", expect.objectContaining({ draft: {}, stage: "collecting", extra_done: false }));
});

test("a lead the Leads API refuses is explained in the chat and can be changed", async () => {
  await mount();
  const draft = { name: "Anita Rao", phone: "9876501234", source: "Instagram", reference: "x" };
  reply({ reply: "Creating the lead…", stage: "confirming", draft, extra_done: true, create: true });
  api.post.mockRejectedValueOnce({ response: { data: { detail: "A lead with this phone number already exists" } } });
  await say("yes");
  expect($$("[data-testid=msg-bot]").pop().textContent).toContain("I couldn't save it: A lead with this phone number already exists");
  reply({ reply: "Okay.", stage: "confirming", draft });
  await say("phone is 9000000001");
  expect(api.post).toHaveBeenLastCalledWith("/assistant/chat", expect.objectContaining({ asking: "change", stage: "confirming" }));
});

test("look-up results show as cards", async () => {
  await mount();
  reply({ reply: "I found 1 lead matching \"ramesh\":", cards: [{ id: "l1", name: "Ramesh Kumar", phone: "9848012345", stage: "New", assigned_to: "Kiran", follow_up_date: "", division: "Furniture" }] });
  await say("find ramesh");
  expect($("[data-testid=chat-card]").textContent).toContain("Ramesh Kumar");
  expect($("[data-testid=chat-card]").textContent).toContain("Owner: Kiran");
});

test("the microphone listens for one answer and sends it by itself", async () => {
  let inst;
  window.webkitSpeechRecognition = function Rec() { inst = this; this.start = jest.fn(); this.stop = jest.fn(); this.abort = jest.fn(); };
  await mount();
  await act(async () => { $("[data-testid=chat-mic]").click(); });
  expect(inst.lang).toBe("en-IN");
  expect(inst.continuous).toBe(false);
  reply({ reply: "How did they hear about us?", asking: "source" });
  await act(async () => { inst.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: "Anita Rao" }], { isFinal: true })] }); });
  await act(async () => { inst.onend(); });
  expect(api.post).toHaveBeenCalledWith("/assistant/chat", expect.objectContaining({ message: "Anita Rao" }));
});

test("without speech support it says so and still chats by typing; a Role that cannot create leads is told", async () => {
  mockCanDo.mockReturnValue(false);
  await mount();
  expect($("[data-testid=chat-unsupported]")).not.toBeNull();
  expect($("[data-testid=chat-mic]").disabled).toBe(true);
  expect($("[data-testid=chat-no-create]")).not.toBeNull();
  reply({ reply: "Your Role can see leads but can't create them." });
  await say("find ramesh");
  expect(api.post).toHaveBeenCalled();
});
