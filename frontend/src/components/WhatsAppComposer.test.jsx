import React, { act } from "react";
import { createRoot } from "react-dom/client";
import WhatsAppComposer from "./WhatsAppComposer";
import api from "@/lib/api";

// "Write with AI" in the composer (docs/AI_FOLLOW_UPS.md): the draft lands in the message box to be edited; nothing is sent.
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("@/components/ui/Dialog", () => ({ children, footer }) => <div>{children}{footer}</div>);
jest.mock("@/components/PhoneField", () => ({ value, onChange, testId }) => (
  <input data-testid={testId} value={value} onChange={(e) => onChange(e.target.value)} />));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const COMPOSE = { phone: "9000000022", phone_country_code: "+91", name: "ZZ Priya", share: null,
  templates: [{ id: "follow-up", name: "Follow-up", filled: "Hi ZZ Priya, just checking in." }] };
let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);

test("Write with AI fills the message with a draft for the chosen language and logs it as an AI draft", async () => {
  api.post.mockImplementation((url) => Promise.resolve({ data: url === "/whatsapp/compose" ? COMPOSE
    : url === "/whatsapp/ai-draft" ? { text: "नमस्ते ZZ Priya, सोफ़े के बारे में कब बात करें?", method: "ai", why: "New enquiry." }
      : { logged: "x" } }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<WhatsAppComposer recordType="lead" recordId="l1" onClose={() => {}} />); });
  expect($("[data-testid=wa-compose-text]").value).toBe("Hi ZZ Priya, just checking in.");

  const lang = $("[data-testid=wa-ai-language]");
  await act(async () => {
    lang.value = "hi";
    lang.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await act(async () => { $("[data-testid=wa-ai-write]").click(); });
  expect(api.post).toHaveBeenCalledWith("/whatsapp/ai-draft", expect.objectContaining({
    record_type: "lead", record_id: "l1", language: "hi", purpose: "auto", tone: "friendly" }));
  expect($("[data-testid=wa-compose-text]").value).toContain("नमस्ते ZZ Priya");
  expect($("[data-testid=wa-ai-note]").textContent).toContain("Written by AI: New enquiry.");
  expect($("[data-testid=wa-ai-note]").textContent).toContain("never includes landing prices or cash");

  await act(async () => { $("[data-testid=wa-compose-open]").click(); });
  expect(api.post).toHaveBeenCalledWith("/whatsapp/sent", expect.objectContaining({ template_id: "ai-draft", template_name: "AI draft" }));
});
