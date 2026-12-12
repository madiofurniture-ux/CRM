import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CustomerProjectPicker from "./CustomerProjectPicker";
import api from "@/lib/api";

// Quotation screens find a person known only from an earlier walk-in (any year) and open "New customer" filled from
// it; nothing is saved until "Add customer" (docs/VISITOR_TO_LEAD.md "Returning walk-ins").
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("react-router-dom", () => ({ Link: ({ children }) => <a>{children}</a> }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const WALKIN = { id: "", kind: "walk_in", source_id: "v9", name: "ZZ Old Walkin", phone: "9000000021",
                 phone_country_code: "+91", last_seen: "2025-09-04" };
let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });

async function render(props) {
  const div = document.createElement("div");
  document.body.appendChild(div);
  root = createRoot(div);
  await act(async () => { root.render(<CustomerProjectPicker onChange={jest.fn()} {...props} />); });
  return div;
}

async function type(div, text) {
  jest.useFakeTimers();
  const input = div.querySelector('[data-testid="cpp-search"]');
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(input, text); input.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { jest.advanceTimersByTime(300); });
  jest.useRealTimers();
  await act(async () => { await Promise.resolve(); await Promise.resolve(); });
}

test("lists an earlier walk-in and opens New customer filled from it, saving nothing", async () => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/customers/search") ? [WALKIN] : [] }));
  const div = await render({ includeWalkIns: true });
  await type(div, "9000000021");
  expect(api.get).toHaveBeenCalledWith("/customers/search?q=9000000021&include_walkins=true", expect.anything());
  const row = div.querySelector('[data-testid="cpp-walkin-v9"]');
  expect(row.textContent).toContain("ZZ Old Walkin");
  await act(async () => { row.click(); });
  expect(div.querySelector('[data-testid="cpp-nc-from-walkin"]').textContent).toContain("2025-09-04");
  expect(div.querySelector('[data-testid="cpp-nc-name"]').value).toBe("ZZ Old Walkin");
  expect(api.post).not.toHaveBeenCalled();
});

test("other screens ask for customers only", async () => {
  api.get.mockResolvedValue({ data: [] });
  const div = await render({});
  await type(div, "Ravi");
  expect(api.get).toHaveBeenCalledWith("/customers/search?q=Ravi", expect.anything());
});
