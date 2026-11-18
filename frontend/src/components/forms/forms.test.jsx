import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DynamicForm from "./DynamicForm";
import FormDialog from "./FormDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn() }, formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let host, root;
const mount = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const change = async (el, value) => {
  const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  await act(async () => { Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value); el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true })); });
};
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
afterEach(() => { if (root) { act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; } jest.clearAllMocks(); });

const f = (key, extra = {}) => ({ key, label: key.toUpperCase(), type: "text", section: "s", editable: true, required: false, options: [], quick: true, detail: true, ...extra });
const config = (fields) => ({ data: { configured: true, version: 1, sections: [{ id: "s", label: "Main" }], fields } });

test("the renderer labels fields, marks required ones, and shows read-only reasons and errors", async () => {
  await mount(<DynamicForm sections={[{ id: "s", label: "Main" }]} fields={[f("name", { required: true }), f("email", { editable: false, readonly: true, help: "Set by sales ops" })]}
                           values={{ name: "", email: "" }} onChange={() => {}} errors={{ name: "NAME is required." }} />);
  const name = host.querySelector("[data-testid=ff-name]");
  expect(host.querySelector(`label[for="${name.id}"]`).textContent).toContain("NAME");
  expect(name.getAttribute("aria-invalid")).toBe("true");
  expect(host.textContent).toContain("NAME is required.");
  const email = host.querySelector("[data-testid=ff-email]");
  expect(email.disabled).toBe(true);
  expect(host.textContent).toContain("Read-only");
});

test("a field hidden by its condition is not rendered until the condition holds", async () => {
  const fields = [f("email"), f("wa", { show_if: { field: "email", op: "nonblank" } })];
  await mount(<DynamicForm sections={[]} fields={fields} values={{ email: "", wa: "" }} onChange={() => {}} />);
  expect(host.querySelector("[data-testid=ff-wa]")).toBeNull();
  act(() => root.unmount());
  await mount(<DynamicForm sections={[]} fields={fields} values={{ email: "a@x.com", wa: "" }} onChange={() => {}} />);
  expect(host.querySelector("[data-testid=ff-wa]")).not.toBeNull();
});

test("Detailed Edit saves only the field that changed, so other stored values are untouched", async () => {
  api.get.mockResolvedValue(config([f("name"), f("email"), f("location")]));
  api.put.mockResolvedValue({ data: { id: "L1" } });
  const record = { id: "L1", name: "Asha", email: "a@x.com", location: "Kondapur" };
  const onClose = jest.fn();
  await mount(<FormDialog module="lead" endpoint="leads" record={record} onClose={onClose} onSaved={() => {}} />);
  await change(document.querySelector("[data-testid=ff-location]"), "Gachibowli");
  await click(document.querySelector("[data-testid=form-save]"));
  expect(api.put).toHaveBeenCalledWith("/leads/L1", { location: "Gachibowli" });
  expect(onClose).toHaveBeenCalled();
});

test("Quick Add stops on a missing required field, fills the auto fields, and posts once filled", async () => {
  api.get.mockResolvedValue(config([f("name", { required: true }), f("source"), f("reference", { quick: false, auto: true, hidden: true, default: "@field:source" }),
    f("date", { quick: false, auto: true, hidden: true, default: "@today", type: "date" })]));
  api.post.mockResolvedValue({ data: { id: "N1" } });
  await mount(<FormDialog module="lead" endpoint="leads" onClose={() => {}} />);
  await click(document.querySelector("[data-testid=form-save]"));
  expect(api.post).not.toHaveBeenCalled();
  expect(document.body.textContent).toContain("NAME is required.");
  await change(document.querySelector("[data-testid=ff-name]"), "Ravi");
  await change(document.querySelector("[data-testid=ff-source]"), "Walk-in");
  await click(document.querySelector("[data-testid=form-save]"));
  expect(api.post).toHaveBeenCalledTimes(1);
  const [url, body] = api.post.mock.calls[0];
  expect(url).toBe("/leads");
  expect(body).toMatchObject({ name: "Ravi", source: "Walk-in", reference: "Walk-in" });
  expect(body.date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
});

test("a server refusal is shown and the dialog stays open", async () => {
  api.get.mockResolvedValue(config([f("name")]));
  api.post.mockRejectedValue({ response: { data: { detail: "“Email” is required." } } });
  const onClose = jest.fn();
  await mount(<FormDialog module="lead" endpoint="leads" onClose={onClose} />);
  await change(document.querySelector("[data-testid=ff-name]"), "Ravi");
  await click(document.querySelector("[data-testid=form-save]"));
  expect(document.body.textContent).toContain("Email");
  expect(onClose).not.toHaveBeenCalled();
});

test("closing with typed-in changes asks first, and cancelling keeps them", async () => {
  api.get.mockResolvedValue(config([f("name")]));
  const onClose = jest.fn();
  const confirm = jest.spyOn(window, "confirm").mockReturnValue(false);
  await mount(<FormDialog module="lead" endpoint="leads" onClose={onClose} />);
  await click([...document.querySelectorAll("button")].find((b) => b.textContent === "Cancel"));
  expect(confirm).not.toHaveBeenCalled();                  // nothing typed yet: closes without asking
  expect(onClose).toHaveBeenCalledTimes(1);
  await change(document.querySelector("[data-testid=ff-name]"), "Ravi");
  await click([...document.querySelectorAll("button")].find((b) => b.textContent === "Cancel"));
  expect(confirm).toHaveBeenCalled();
  expect(onClose).toHaveBeenCalledTimes(1);                // declined: still open, text still there
  expect(document.querySelector("[data-testid=ff-name]").value).toBe("Ravi");
  confirm.mockRestore();
});

test("opening another lead in the same drawer shows that lead, never the last one's values", async () => {
  api.get.mockResolvedValue(config([f("name"), f("location")]));
  const deepak = { id: "L1", name: "Deepak", location: "Kondapur" };
  const kiran = { id: "L2", name: "Kiran", location: "" };
  await mount(<FormDialog module="lead" endpoint="leads" record={deepak} onClose={() => {}} onSaved={() => {}} />);
  expect(document.querySelector("[data-testid=ff-name]").value).toBe("Deepak");
  await act(async () => { root.render(<FormDialog module="lead" endpoint="leads" record={kiran} onClose={() => {}} onSaved={() => {}} />); });
  expect(document.querySelector("[data-testid=ff-name]").value).toBe("Kiran");
  expect(document.querySelector("[data-testid=ff-location]").value).toBe("");
});
