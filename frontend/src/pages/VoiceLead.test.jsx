import React, { act } from "react";
import { createRoot } from "react-dom/client";
import VoiceLead from "./VoiceLead";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }), { virtual: true });
jest.mock("@/components/Topbar", () => () => null);
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "u1", name: "Sana" }, canDo: () => true }) }));
jest.mock("@/hooks/usePicklists", () => () => ({ values: (k, cur) => [...["Walk-in", "Instagram", "Referral"], ...(cur && !["Walk-in", "Instagram", "Referral"].includes(cur) ? [cur] : [])] }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; delete window.webkitSpeechRecognition; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const setVal = (el, v) => {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
};
const mount = async () => {
  api.get.mockResolvedValue({ data: { ai: false } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<VoiceLead />); });
};

const DRAFT = { draft: { name: "Ramesh Kumar", phone: "9848012345", requirement: "3 seater sofa", division: "Furniture", source: "Instagram", reference: "Instagram",
  value: 500000, follow_up_date: "2026-11-17", location: "", notes: "" }, method: "rules", ai_note: "", missing: [], transcript: "x" };

test("a browser with no speech support says so and still lets the note be typed", async () => {
  await mount();
  expect($("[data-testid=voice-unsupported]")).not.toBeNull();
  expect($("[data-testid=voice-mic]").disabled).toBe(true);
  await act(async () => { setVal($("[data-testid=voice-text]"), "hello"); });
  expect($("[data-testid=voice-read]").disabled).toBe(false);
});

test("what is spoken appears as text, which becomes a checked draft and then a lead", async () => {
  let inst;
  window.webkitSpeechRecognition = function Rec() { inst = this; this.start = jest.fn(); this.stop = jest.fn(); };
  await mount();
  await act(async () => { $("[data-testid=voice-mic]").click(); });
  expect(inst.lang).toBe("en-IN");
  await act(async () => { inst.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: "customer name is Ramesh Kumar phone 98480 12345" }], { isFinal: true })] }); });
  expect($("[data-testid=voice-text]").value).toBe("customer name is Ramesh Kumar phone 98480 12345");

  api.post.mockResolvedValueOnce({ data: DRAFT });
  await act(async () => { $("[data-testid=voice-read]").click(); });
  expect(api.post).toHaveBeenCalledWith("/voice/lead-draft", { text: "customer name is Ramesh Kumar phone 98480 12345", language: "en-IN" });
  expect($("[data-testid=vd-name]").value).toBe("Ramesh Kumar");
  expect($("[data-testid=voice-method]").textContent).toBe("Read by simple rules");
  expect($("[data-testid=voice-create]").disabled).toBe(false);

  api.post.mockResolvedValueOnce({ data: { id: "l1", name: "Ramesh Kumar", follow_up_date: "2026-11-17" } });
  await act(async () => { $("[data-testid=voice-create]").click(); });
  const [url, body] = api.post.mock.calls[1];
  expect(url).toBe("/leads");
  expect(body).toMatchObject({ name: "Ramesh Kumar", phone: "9848012345", source: "Instagram", reference: "Instagram", division: "Furniture", divisions: ["Furniture"],
    value: 500000, follow_up_date: "2026-11-17", stage: "New", assigned_to: "Sana", remarks: "customer name is Ramesh Kumar phone 98480 12345", check_with_manager: false });
  expect($("[data-testid=voice-made]").textContent).toContain("Ramesh Kumar is now a lead");
});

test("a lead cannot be created until what the Leads form needs is filled in; no phone can go to the manager", async () => {
  await mount();
  await act(async () => { setVal($("[data-testid=voice-text]"), "Customer Meena wants a bed"); });
  api.post.mockResolvedValueOnce({ data: { ...DRAFT, draft: { ...DRAFT.draft, name: "Meena", phone: "", source: "", reference: "" }, missing: ["phone", "source", "reference"] } });
  await act(async () => { $("[data-testid=voice-read]").click(); });
  expect($("[data-testid=voice-lacking]").textContent).toBe("Still needed: Phone, Source, Reference.");
  expect($("[data-testid=voice-create]").disabled).toBe(true);
  await act(async () => { $("[data-testid=vd-manager]").click(); });
  await act(async () => { setVal($("[data-testid=vd-source]"), "Referral"); });
  await act(async () => { setVal($("[data-testid=vd-reference]"), "Suresh"); });
  expect($("[data-testid=voice-create]").disabled).toBe(false);
  api.post.mockRejectedValueOnce({ response: { data: { detail: "A lead with this phone number already exists" } } });
  await act(async () => { $("[data-testid=voice-create]").click(); });
  expect($("[data-testid=voice-error]").textContent).toContain("already exists");
  expect($("[data-testid=voice-made]")).toBeNull();
});
