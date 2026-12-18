import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CategoryPicker from "./CategoryPicker";
import api from "@/lib/api";
import { toast } from "sonner";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/hooks/usePicklists", () => ({ __esModule: true, default: () => ({}), reloadPicklists: jest.fn() }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
const $ = (sel) => document.querySelector(sel);
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });

const mount = async (props) => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<CategoryPicker testId="cat" {...props} />); });
};
const pick = async (value) => {
  const el = $("[data-testid=cat]");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
};

test("offers the division's categories and adds a new one there", async () => {
  api.get.mockResolvedValue({ data: { values: ["Beds", "Sofas"], can_add: true } });
  api.post.mockResolvedValue({ data: { name: "Recliners", added: true, values: ["Beds", "Recliners", "Sofas"] } });
  const onChange = jest.fn();
  await mount({ division: "furniture", value: "", onChange });
  expect(api.get).toHaveBeenCalledWith("/stock-categories?division=furniture", { skipCache: true });
  const labels = [...document.querySelectorAll("option")].map((o) => o.textContent);
  expect(labels).toEqual(["—", "Beds", "Sofas", "+ New category…"]);

  await pick("__new_category__");
  const input = $("[data-testid=cat-new-name]");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, "Recliners");
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { $("[data-testid=cat-new-add]").click(); });
  expect(api.post).toHaveBeenCalledWith("/stock-categories", { name: "Recliners", division: "furniture" });
  expect(onChange).toHaveBeenCalledWith("Recliners");
  expect(toast.success).toHaveBeenCalledWith("Added Recliners");
  expect($("[data-testid=cat]")).not.toBeNull();
});

test("someone who can't add stock sees no New category choice, and an old value stays", async () => {
  api.get.mockResolvedValue({ data: { values: ["Sofas"], can_add: false } });
  await mount({ division: "map", value: "Old one", onChange: jest.fn() });
  const labels = [...document.querySelectorAll("option")].map((o) => o.textContent);
  expect(labels).toEqual(["—", "Sofas", "Old one"]);
});
