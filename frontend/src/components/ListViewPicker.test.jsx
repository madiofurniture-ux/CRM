import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ListViewPicker from "./ListViewPicker";
import useListViews, { viewIsDirty, recentRows, snapshotKey } from "@/hooks/useListViews";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn(), post: jest.fn(), delete: jest.fn() }, formatApiError: () => "" }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const VIEWS = [
  { id: "recent", scope: "recent", label: "Recently viewed" },
  { id: "mine_open", scope: "mine_open", label: "My open leads" },
  { id: "all", scope: "all", label: "All leads" },
];
const SAVED = [
  { id: "v1", name: "Hot MAP", filters: { scope: "mine_open", division: "MAP" }, layout: "board", shared: false, mine: true, can_edit: true },
  { id: "v2", name: "Team board", filters: { scope: "all" }, layout: "table", shared: true, mine: false, can_edit: false },
];

describe("list view helpers", () => {
  test("a built-in view is changed only by a filter, never by its layout", () => {
    const all = { ...VIEWS[2], builtin: true };
    expect(viewIsDirty(all, { scope: "all", division: "All", stage: "All", custom: {}, columns: {} }, "board")).toBe(false);
    expect(viewIsDirty(all, { scope: "all", division: "MAP" }, "table")).toBe(true);
  });

  test("a saved view is changed by its filters or its layout", () => {
    const v = { ...SAVED[0], builtin: false };
    expect(viewIsDirty(v, { scope: "mine_open", division: "MAP", stage: "All", columns: {} }, "board")).toBe(false);
    expect(viewIsDirty(v, { scope: "mine_open", division: "MAP" }, "table")).toBe(true);
    expect(viewIsDirty(v, { scope: "mine_open", division: "Furniture" }, "board")).toBe(true);
  });

  test("recently viewed keeps the order opened and only rows the list has", () => {
    const rows = [{ id: "a" }, { id: "b" }, { id: "c" }];
    expect(recentRows(rows, ["c", "zz", "a"]).map((r) => r.id)).toEqual(["c", "a"]);
    expect(snapshotKey({ b: "", a: { x: [] }, c: 1 })).toBe('{"c":1}');
  });
});

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); window.localStorage.clear(); });

function Harness({ onApply, filters = { scope: "all" }, dirty = false, canShare = false }) {
  const lv = useListViews("leads", VIEWS);
  return <ListViewPicker objectLabel="Leads" lv={lv} builtins={VIEWS} filters={filters} layout="table"
                         dirty={dirty} onApply={onApply} canShare={canShare} testid="lv" />;
}

const mount = async (props) => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/saved-views") ? SAVED : [{ record_id: "L9" }] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Harness {...props} />); });
  return host;
};
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
const click = async (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });

test("lists the built-in, own and shared views and replays the one picked", async () => {
  const onApply = jest.fn();
  const host = await mount({ onApply });
  expect(q(host, "lv-button").textContent).toContain("All leads");          // first visit opens "All", as the list did before
  await click(q(host, "lv-button"));
  const text = host.textContent;
  expect(text).toContain("My views");
  expect(text).toContain("Shared with everyone");
  await click(q(host, "lv-option-v1"));
  expect(onApply).toHaveBeenCalledWith(expect.objectContaining({ id: "v1", layout: "board" }));
  expect(q(host, "lv-button").textContent).toContain("Hot MAP");
  expect(window.localStorage.getItem("madio.filter.leads.listView")).toBe('"v1"');
});

test("saves the current filters as a new private view", async () => {
  api.post.mockResolvedValue({ data: { id: "v3", name: "Mine", filters: { scope: "all", stage: "New" }, layout: "table", mine: true, can_edit: true } });
  const host = await mount({ onApply: jest.fn(), filters: { scope: "all", stage: "New" }, dirty: true });
  expect(q(host, "lv-dirty")).not.toBeNull();
  await click(q(host, "lv-controls"));
  expect(q(host, "lv-rename")).toBeNull();                  // a built-in can't be renamed
  await click(q(host, "lv-new"));
  expect(q(host, "lv-share")).toBeNull();                   // only an admin is offered sharing
  const input = q(host, "lv-name");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, "Mine");
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await click(q(host, "lv-name-save"));
  expect(api.post).toHaveBeenCalledWith("/saved-views", { entity: "leads", name: "Mine", filters: { scope: "all", stage: "New" }, layout: "table", shared: false });
  expect(q(host, "lv-button").textContent).toContain("Mine");
});

function RestoreHarness({ onApply }) {
  const lv = useListViews("leads", VIEWS);
  React.useEffect(() => { if (lv.toApply) { onApply(lv.toApply); lv.applied(); } }, [lv.toApply]); // eslint-disable-line react-hooks/exhaustive-deps
  return <ListViewPicker objectLabel="Leads" lv={lv} builtins={VIEWS} filters={{ scope: "all" }} layout="table"
                         dirty={false} onApply={onApply} canShare={false} testid="lv" />;
}

const mountRestore = async (onApply) => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/saved-views") ? SAVED : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<RestoreHarness onApply={onApply} />); });
  return host;
};

test("a remembered saved view is replayed once its filters have loaded", async () => {
  window.localStorage.setItem("madio.filter.leads.listView", '"v1"');
  const onApply = jest.fn();
  await mountRestore(onApply);
  expect(onApply).toHaveBeenCalledTimes(1);
  expect(onApply).toHaveBeenCalledWith(expect.objectContaining({ id: "v1", filters: { scope: "mine_open", division: "MAP" } }));
});

test("a remembered view that no longer exists falls back to All and clears the filters", async () => {
  window.localStorage.setItem("madio.filter.leads.listView", '"gone"');
  const onApply = jest.fn();
  const host = await mountRestore(onApply);
  expect(onApply).toHaveBeenCalledWith(expect.objectContaining({ id: "all" }));
  expect(q(host, "lv-button").textContent).toContain("All leads");
});

test("deleting the chosen view goes back to All and clears its filters", async () => {
  window.localStorage.setItem("madio.filter.leads.listView", '"v1"');
  api.delete.mockResolvedValue({ data: { ok: true } });
  const confirm = jest.spyOn(window, "confirm").mockReturnValue(true);
  const onApply = jest.fn();
  const host = await mountRestore(onApply);
  await click(q(host, "lv-controls"));
  await click(q(host, "lv-delete"));
  expect(api.delete).toHaveBeenCalledWith("/saved-views/v1");
  expect(onApply).toHaveBeenLastCalledWith(expect.objectContaining({ id: "all" }));
  expect(q(host, "lv-button").textContent).toContain("All leads");
  confirm.mockRestore();
});
