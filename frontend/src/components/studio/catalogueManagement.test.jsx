import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AttributeFilters from "./AttributeFilters";
import ProductManager from "./ProductManager";
import { attributeParams, attributeRows, checkDocFile, checkImageFile, formatAttr, productQuery, schemaKey } from "./studioUtils";

jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
const mockApi = { put: jest.fn(), post: jest.fn(), delete: jest.fn(), request: jest.fn() };
jest.mock("@/lib/api", () => ({ __esModule: true, default: { put: (...a) => mockApi.put(...a), post: (...a) => mockApi.post(...a), delete: (...a) => mockApi.delete(...a), request: (...a) => mockApi.request(...a) } }));
jest.mock("@/lib/pdf", () => ({ downloadFile: jest.fn() }));

global.IS_REACT_ACT_ENVIRONMENT = true;

const SCHEMA = {
  Furniture: [{ key: "room", label: "Room", kind: "one", choices: [] }, { key: "material", label: "Material", kind: "many", choices: [] }, { key: "width_mm", label: "Width (mm)", kind: "mm", choices: [] }],
  "D&W": [{ key: "configuration", label: "Configuration", kind: "one", choices: ["Sliding", "Fixed"] }],
  MAP: [{ key: "sample_available", label: "Sample available", kind: "bool", choices: [] }],
};

test("division names map to schema keys and the query is one URL with repeated values", () => {
  expect(["Furniture", "Doors & Windows", "D&W", "map", "Other", ""].map(schemaKey)).toEqual(["Furniture", "D&W", "D&W", "MAP", "", ""]);
  const sp = new URLSearchParams("division=Furniture&material=Oak&material=Steel&width_min=1000&empty=");
  expect(productQuery(sp, 2, 24)).toBe("/studio/products?page=2&page_size=24&division=Furniture&material=Oak&material=Steel&width_min=1000");
  expect(attributeParams(sp)).toEqual(["material", "material", "width_min", "empty"]);
});

test("only attributes with a value are shown, formatted with their units; nothing empty or invented", () => {
  expect(formatAttr(1800, "mm")).toBe("1,800 mm");
  expect(formatAttr(true, "bool")).toBe("Yes");
  expect(formatAttr(false, "bool")).toBe("No");
  expect(formatAttr(["Oak", "Steel"], "many")).toBe("Oak, Steel");
  expect(["", null, undefined, []].map((v) => formatAttr(v, "one"))).toEqual(["", "", "", ""]);
  expect(attributeRows(SCHEMA, "Furniture", { room: "Dining", width_mm: 1800, material: [], other: "x" }))
    .toEqual([{ key: "room", label: "Room", text: "Dining" }, { key: "width_mm", label: "Width (mm)", text: "1,800 mm" }]);
  expect(attributeRows(SCHEMA, "Furniture", undefined)).toEqual([]);
});

test("picture and document files are checked before they are sent", () => {
  const f = (name, type, size) => ({ name, type, size });
  expect(checkImageFile(f("a.png", "image/png", 10), { image_mb: 8 })).toBe("");
  expect(checkImageFile(f("a.gif", "image/gif", 10))).toMatch(/JPG, PNG or WEBP/);
  expect(checkImageFile(f("a.png", "image/gif", 10))).toMatch(/JPG, PNG or WEBP/);
  expect(checkImageFile(f("a.png", "image/png", 0))).toMatch(/empty/);
  expect(checkImageFile(f("a.png", "image/png", 9 * 1048576), { image_mb: 8 })).toMatch(/too large/);
  expect(checkImageFile(f("..\\a.png", "image/png", 10))).toMatch(/JPG/);
  expect(checkImageFile(null)).toMatch(/Choose/);
  expect(checkDocFile(f("s.pdf", "application/pdf", 10), { document_mb: 20 })).toBe("");
  expect(checkDocFile(f("s.exe", "", 10))).toMatch(/PDF/);
  expect(checkDocFile(f("s.pdf", "", 21 * 1048576), { document_mb: 20 })).toMatch(/too large/);
});

let host, root;
const mount = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
afterEach(() => { if (root) { act(() => root.unmount()); host.remove(); root = undefined; } Object.values(mockApi).forEach((m) => m.mockReset()); });

describe("AttributeFilters", () => {
  const facets = { attributes: { room: { Dining: 2, "Living Room": 1 }, material: { Oak: 2 } }, ranges: { width_mm: { min: 1800, max: 2200, count: 2 } } };
  test("lists only the values products really have, toggles them, and resets", async () => {
    const onToggle = jest.fn(), onSet = jest.fn(), onClear = jest.fn();
    await mount(<AttributeFilters division="Furniture" schema={SCHEMA} facets={facets} params={new URLSearchParams("division=Furniture&room=Dining")} onToggle={onToggle} onSet={onSet} onClear={onClear} />);
    const labels = [...host.querySelectorAll("legend")].map((l) => l.textContent);
    expect(labels).toEqual(["Room", "Material", "Size (mm)"]);
    expect(host.textContent).not.toMatch(/Configuration|Sample/);                 // other divisions' filters never show
    const dining = [...host.querySelectorAll("button")].find((b) => b.textContent.startsWith("Dining"));
    expect(dining.getAttribute("aria-pressed")).toBe("true");
    await click([...host.querySelectorAll("button")].find((b) => b.textContent.startsWith("Living Room")));
    expect(onToggle).toHaveBeenCalledWith("room", "Living Room");
    await click([...host.querySelectorAll("button")].find((b) => /Reset/.test(b.textContent)));
    expect(onClear).toHaveBeenCalled();
    expect(host.querySelector('input[aria-label="width min (mm)"]')).toBeTruthy();
  });
  test("says so, instead of inventing choices, when no product has details; and hides without a division", async () => {
    await mount(<AttributeFilters division="MAP" schema={SCHEMA} facets={{ attributes: {}, ranges: {} }} params={new URLSearchParams("division=MAP")} onToggle={jest.fn()} onSet={jest.fn()} onClear={jest.fn()} />);
    expect(host.querySelector('[data-testid="no-attribute-filters"]').textContent).toMatch(/No product in this division/);
    act(() => root.unmount()); host.remove();
    await mount(<AttributeFilters division="" schema={SCHEMA} facets={facets} params={new URLSearchParams("")} onToggle={jest.fn()} onSet={jest.fn()} onClear={jest.fn()} />);
    expect(host.innerHTML).toBe("");
  });
  test("a yes/no attribute filters with true / false", async () => {
    const onSet = jest.fn();
    await mount(<AttributeFilters division="MAP" schema={SCHEMA} facets={{ attributes: { sample_available: { Yes: 3 } }, ranges: {} }} params={new URLSearchParams("division=MAP")} onToggle={jest.fn()} onSet={onSet} onClear={jest.fn()} />);
    await click([...host.querySelectorAll("button")].find((b) => b.textContent.startsWith("Yes")));
    expect(onSet).toHaveBeenCalledWith("sample_available", "true");
  });
});

describe("ProductManager", () => {
  const product = { sku: "MV-1", name: "Table", division: "Furniture", images: [], image_info: [], image_rev: 0, attributes: {}, datasheets: [] };
  const config = { attribute_schema: SCHEMA, limits: { images: 8, image_mb: 8, document_mb: 20 }, datasheet_types: ["Datasheet"], can_manage_documents: true, storage: { datasheets_ready: false, problem: "File storage isn't set up" } };
  const tab = async (name) => click([...host.querySelectorAll('[role="tab"]')].find((t) => t.textContent === name));

  test("documents cannot be added where storage would not survive a restart, and the reason is shown", async () => {
    await mount(<ProductManager product={product} config={config} onChange={jest.fn()} onClose={jest.fn()} />);
    await tab("Datasheets");
    expect(host.querySelector('[role="alert"]').textContent).toMatch(/File storage isn't set up/);
    expect(host.querySelector('input[aria-label="Document file"]')).toBeNull();
  });
  test("people without the Documents permission can read but not add", async () => {
    await mount(<ProductManager product={product} config={{ ...config, can_manage_documents: false }} onChange={jest.fn()} onClose={jest.fn()} />);
    await tab("Datasheets");
    expect(host.querySelector('[role="status"]').textContent).toMatch(/need the Documents permission/);
    expect(host.querySelector('input[aria-label="Document file"]')).toBeNull();
  });
  test("a bad picture is refused on the page and never sent", async () => {
    await mount(<ProductManager product={product} config={config} onChange={jest.fn()} onClose={jest.fn()} />);
    await tab("Pictures");
    const input = host.querySelector('input[aria-label="Picture file"]');
    Object.defineProperty(input, "files", { value: [new File(["x"], "evil.exe", { type: "application/octet-stream" })], configurable: true });
    await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
    expect(host.querySelector('[role="alert"]').textContent).toMatch(/JPG, PNG or WEBP/);
    expect([...host.querySelectorAll("button")].find((b) => /Add picture/.test(b.textContent)).disabled).toBe(true);
    expect(mockApi.post).not.toHaveBeenCalled();
  });
  test("saving details sends only what changed and shows a server refusal in words", async () => {
    mockApi.put.mockRejectedValueOnce({ response: { status: 400, data: { detail: "“Garage” isn't one of the allowed room values." } } });
    await mount(<ProductManager product={product} config={config} onChange={jest.fn()} onClose={jest.fn()} />);
    const room = [...host.querySelectorAll("label")].find((l) => l.textContent.startsWith("Room")).querySelector("input");
    await act(async () => { const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set; set.call(room, "Garage"); room.dispatchEvent(new Event("input", { bubbles: true })); });
    await click([...host.querySelectorAll("button")].find((b) => b.textContent === "Save details"));
    expect(mockApi.put).toHaveBeenCalledWith("/studio/products/MV-1/attributes", { attributes: { room: "Garage" } });
    expect(host.querySelector('[role="alert"]').textContent).toMatch(/Garage/);
  });
});
