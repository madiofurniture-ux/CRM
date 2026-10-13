import React, { act } from "react";
import { createRoot } from "react-dom/client";
import FormBuilder from "./FormBuilder";
import api from "@/lib/api";

jest.mock("@/components/Topbar", () => ({ __esModule: true, default: ({ title }) => <h1>{title}</h1> }));
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn(), delete: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const fld = (key, extra = {}) => ({ key, source: "builtin", label: key, help: "", type: "text", quick: false, detail: true, required: false, section: "s", order: 0,
  default: null, options: [], readonly: false, enabled: true, visible_roles: [], edit_roles: [], show_if: null, required_if: null, ...extra });
const cfg = { sections: [{ id: "s", label: "Main", order: 0 }], fields: [fld("name", { quick: true, required: true }), fld("email")] };
const admin = { module: "lead", division: "", catalog: [{ key: "name", label: "Name", type: "text", required_by_model: true }, { key: "location", label: "Location", type: "text", required_by_model: false }],
  custom_fields: [], protected: [], default: cfg, draft: null, published: null, history: [] };

let host, root;
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
beforeEach(() => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/forms/modules") ? [{ module: "lead", label: "Leads" }] : url.startsWith("/roles") ? [] : admin }));
  api.put.mockResolvedValue({ data: {} });
  api.post.mockResolvedValue({ data: {} });
});
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; jest.clearAllMocks(); });
const mount = async () => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(<FormBuilder />); }); };

test("it shows the built-in layout, previews both forms, and lists fields not yet on the form", async () => {
  await mount();
  expect(document.body.textContent).toContain("Nothing published");
  expect(document.body.textContent).toContain("Preview — Quick Add");
  expect(document.body.textContent).toContain("Preview — Detailed Edit");
  const add = [...document.querySelectorAll("select")].find((s) => s.textContent.includes("Location"));
  expect(add).toBeTruthy();
});

test("reordering a field moves it, and publishing saves the draft first and then publishes it", async () => {
  await mount();
  await click(document.querySelector('[aria-label="Move name down"]'));
  const labels = [...document.querySelectorAll('input[aria-label^="Label for"]')].map((i) => i.getAttribute("aria-label"));
  expect(labels).toEqual(["Label for email", "Label for name"]);
  const publish = [...document.querySelectorAll("button")].find((b) => b.textContent === "Publish");
  await click(publish);
  expect(api.put).toHaveBeenCalledWith("/forms/lead/draft", expect.objectContaining({ division: "", config: expect.objectContaining({ fields: [expect.objectContaining({ key: "email", order: 0 }), expect.objectContaining({ key: "name", order: 1 })] }) }));
  expect(api.post).toHaveBeenCalledWith("/forms/lead/publish?division=");
});
