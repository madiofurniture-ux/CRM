import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SoldOutDialog from "./SoldOutDialog";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { post: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);
const type = (el, value) => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
};

test("only some pieces sold: the rest stay on sale, and free pieces of an item held by an order can go", async () => {
  api.post.mockImplementation((url) => Promise.resolve({ data: url === "/inventory/sold-out/preview"
    ? { mark: [{ id: "i1", sku: "A-1", name: "ZZ Chair", qty: 5, reserved: 0, free: 5 }],
        skip: [{ id: "i2", sku: "A-2", name: "ZZ Table", qty: 3, reserved: 1, free: 2, why: "1 held" },
               { id: "i3", sku: "A-3", name: "ZZ Lamp", qty: 0, reserved: 0, free: 0, why: "Already sold out" }],
        units: 5, reasons: ["Sold earlier, not recorded"] }
    : { run_id: "r1", marked: [{ id: "i1", partial: true }, { id: "i2", partial: true }], units: 4 } }));
  const onDone = jest.fn();
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<SoldOutDialog ids={["i1", "i2", "i3"]} onClose={() => {}} onDone={onDone} />); });
  await act(async () => {});

  // Starts at all of it; the held item starts at none, and can't go past its free pieces.
  expect($("[data-testid=sold-out-left-i1]").textContent).toContain("0, Sold");
  expect($("[data-testid=sold-out-qty-i2]").value).toBe("0");
  expect($("[data-testid=sold-out-skip]").textContent).toContain("ZZ Lamp");
  await act(async () => { type($("[data-testid=sold-out-qty-i1]"), "2"); });
  await act(async () => { type($("[data-testid=sold-out-qty-i2]"), "9"); });
  expect($("[data-testid=sold-out-left-i1]").textContent).toContain("3 left");
  expect($("[data-testid=sold-out-left-i2]").textContent).toContain("1 left");
  expect($("[data-testid=sold-out-confirm]").textContent).toContain("Mark 4 pcs sold");

  await act(async () => { $("[data-testid=sold-out-confirm]").click(); });
  expect(api.post).toHaveBeenLastCalledWith("/inventory/sold-out",
    { ids: ["i1", "i2"], quantities: { i1: 2, i2: 2 }, reason: "Sold earlier, not recorded", note: "" });
  expect(onDone).toHaveBeenCalled();
});
