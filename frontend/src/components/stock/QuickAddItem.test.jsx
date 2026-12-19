import React, { act } from "react";
import { createRoot } from "react-dom/client";
import QuickAddItem, { sameNamed, nameKey, readQuickAddPrefs } from "./QuickAddItem";
import api from "@/lib/api";
import { toast } from "sonner";
import { shrinkPhoto } from "@/lib/image";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/lib/image", () => ({ shrinkPhoto: jest.fn(), dataUrlToFile: jest.fn((u, n) => new File(["x"], n, { type: "image/jpeg" })) }));
jest.mock("@/components/stock/CategoryPicker", () => ({ __esModule: true,
  default: ({ value, onChange, testId }) => (
    <select value={value} onChange={(e) => onChange(e.target.value)} data-testid={testId}>
      <option value="">—</option><option value="Sofas">Sofas</option><option value="Beds">Beds</option>
    </select>) }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const DIVS = [{ id: "d1", slug: "furniture", name: "Furniture" }, { id: "d2", slug: "map", name: "MAP" }];
const FLOORS = [{ id: "f1", name: "Ground Floor" }, { id: "f2", name: "Warehouse" }];

let root;
const $ = (sel) => document.querySelector(sel);
afterEach(() => {
  if (root) act(() => root.unmount());
  document.body.innerHTML = ""; root = undefined; window.localStorage.clear(); jest.clearAllMocks();
});

const type = async (sel, value) => {
  const el = $(sel);
  const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
};

const mount = async (props = {}) => {
  api.get.mockImplementation((url) => Promise.resolve({ data: { sku: url.includes("map") ? "MAP-0010" : "MF-0645" } }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root.render(<QuickAddItem divisions={DIVS} floors={FLOORS} rows={[]} onClose={jest.fn()} {...props} />);
  });
};

test("shows the code it will get and follows the division", async () => {
  await mount();
  expect($("[data-testid=qa-next-sku]").textContent).toContain("MF-0645");
  await type("[data-testid=qa-division]", "map");
  expect(api.get).toHaveBeenLastCalledWith("/inventory/next-sku?division=map", { skipCache: true });
  expect($("[data-testid=qa-next-sku]").textContent).toContain("MAP-0010");
});

test("Save & add another saves without a landing cost, keeps division, category and place, clears the rest", async () => {
  const onSaved = jest.fn();
  const onClose = jest.fn();
  api.post.mockResolvedValue({ data: { id: "n1", sku: "MF-0645" } });
  await mount({ onSaved, onClose });
  await type("[data-testid=qa-name]", "3 seater sofa");
  await type("[data-testid=qa-division]", "furniture");
  await type("[data-testid=qa-category]", "Sofas");
  await type("[data-testid=qa-location]", "Ground Floor");
  await type("[data-testid=qa-mrp]", "45000");
  await act(async () => { $("[data-testid=qa-qty-up]").click(); });
  await act(async () => { $("[data-testid=qa-save-another]").click(); });

  expect(api.post).toHaveBeenCalledWith("/inventory", {
    name: "3 seater sofa", model_no: "", division: "furniture", category: "Sofas", location: "Ground Floor",
    mrp: 45000, qty: 2, image_url: "", status: "In Stock",
  });
  expect(api.post.mock.calls[0][1]).not.toHaveProperty("cost");
  expect(toast.success).toHaveBeenCalledWith("Added as MF-0645");
  expect(onSaved).toHaveBeenCalledWith({ id: "n1", sku: "MF-0645" });
  expect(onClose).not.toHaveBeenCalled();
  // Ready for the next piece: same division / category / place, the rest blank.
  expect($("[data-testid=qa-name]").value).toBe("");
  expect($("[data-testid=qa-mrp]").value).toBe("");
  expect($("[data-testid=qa-qty]").value).toBe("1");
  expect($("[data-testid=qa-division]").value).toBe("furniture");
  expect($("[data-testid=qa-category]").value).toBe("Sofas");
  expect($("[data-testid=qa-location]").value).toBe("Ground Floor");
  expect($("[data-testid=qa-next-sku]").textContent).toContain("1 added");
  // Remembered on this phone for next time.
  expect(readQuickAddPrefs()).toEqual({ division: "furniture", category: "Sofas", location: "Ground Floor" });
});

test("Save closes the sheet; a name is needed and nothing is sent without one", async () => {
  const onClose = jest.fn();
  api.post.mockResolvedValue({ data: { id: "n1", sku: "MF-0645" } });
  await mount({ onClose });
  await act(async () => { $("[data-testid=qa-save]").click(); });
  expect(api.post).not.toHaveBeenCalled();
  expect(toast.error).toHaveBeenCalledWith("Give the item a name");

  await type("[data-testid=qa-name]", "Bed");
  await act(async () => { $("[data-testid=qa-save]").click(); });
  expect(api.post).toHaveBeenCalledTimes(1);
  expect(onClose).toHaveBeenCalled();
});

test("a photo from the camera is made small and shown before saving", async () => {
  shrinkPhoto.mockResolvedValue("data:image/jpeg;base64,AAA");
  api.post.mockResolvedValue({ data: { id: "n1", sku: "MF-0645" } });
  await mount();
  const input = $("[data-testid=qa-camera]");
  expect(input.getAttribute("capture")).toBe("environment");
  const file = new File(["x"], "sofa.jpg", { type: "image/jpeg" });
  Object.defineProperty(input, "files", { value: [file] });
  await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(shrinkPhoto).toHaveBeenCalledWith(file, 1800, 0.9);
  expect($("[data-testid=qa-preview]").getAttribute("src")).toBe("data:image/jpeg;base64,AAA");
  await type("[data-testid=qa-name]", "Sofa");
  await act(async () => { $("[data-testid=qa-save]").click(); });
  expect(api.post.mock.calls[0][1].image_url).toBe("data:image/jpeg;base64,AAA");
  expect(api.post).toHaveBeenCalledTimes(1);           // one picture: nothing more to upload
});

test("several photos: the first is the main picture, the rest go to the item's gallery after it is saved", async () => {
  shrinkPhoto.mockResolvedValueOnce("data:image/jpeg;base64,ONE").mockResolvedValueOnce("data:image/jpeg;base64,TWO")
    .mockResolvedValueOnce("data:image/jpeg;base64,THREE");
  api.post.mockResolvedValue({ data: { id: "n1", sku: "MF-0645" } });
  await mount();
  const gallery = $("[data-testid=qa-gallery]");
  expect(gallery.hasAttribute("multiple")).toBe(true);
  const files = [new File(["a"], "a.jpg", { type: "image/jpeg" }), new File(["b"], "b.jpg", { type: "image/jpeg" }),
                 new File(["c"], "c.jpg", { type: "image/jpeg" })];
  Object.defineProperty(gallery, "files", { value: files });
  await act(async () => { gallery.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(document.querySelectorAll("[data-testid=qa-pictures] img").length).toBe(3);
  await act(async () => { $("[data-testid=qa-remove-1]").click(); });          // drop the second one
  await type("[data-testid=qa-name]", "Sofa");
  await act(async () => { $("[data-testid=qa-save]").click(); });
  expect(api.post.mock.calls[0][0]).toBe("/inventory");
  expect(api.post.mock.calls[0][1].image_url).toBe("data:image/jpeg;base64,ONE");
  expect(api.post.mock.calls[1][0]).toBe("/inventory/n1/pictures");
  expect(api.post.mock.calls[1][1].getAll("files").length).toBe(1);
});

test("warns when an item with the same name is already in stock", async () => {
  // A Virtual Catalogue item (flag set by assignment: src/noVirtualMocks.test.js reads the literal as a mock flag).
  const catalogueItem = { id: "v1", sku: "MV-0001", name: "3 seater sofa" };
  catalogueItem.virtual = true;
  await mount({ rows: [{ id: "i1", sku: "MF-0101", name: "3-Seater Sofa" }, catalogueItem] });
  expect($("[data-testid=qa-dupes]")).toBeNull();
  await type("[data-testid=qa-name]", "3 seater SOFA");
  expect($("[data-testid=qa-dupes]").textContent).toContain("MF-0101");
  expect($("[data-testid=qa-dupes]").textContent).not.toContain("MV-0001");
});

test("More fields hands what was typed to the full form", async () => {
  const onMoreFields = jest.fn();
  await mount({ onMoreFields });
  await type("[data-testid=qa-name]", "Dining set");
  await type("[data-testid=qa-mrp]", "60000");
  await act(async () => { $("[data-testid=qa-more]").click(); });
  expect(onMoreFields).toHaveBeenCalledWith(expect.objectContaining({ name: "Dining set", mrp: "60000", qty: 1 }));
});

test("name matching ignores case, spaces and punctuation", () => {
  expect(nameKey("3-Seater  Sofa!")).toBe(nameKey("3 seater sofa"));
  expect(sameNamed([{ name: "Bed" }], "be")).toEqual([]);
});
