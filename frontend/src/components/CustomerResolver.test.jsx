import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CustomerResolver from "./CustomerResolver";
import api from "@/lib/api";

// A person known only from an earlier walk-in (no customer record) is offered on Log Visitor / New Lead, marked as
// such, and handed to the form with no customer id (docs/VISITOR_TO_LEAD.md "Returning walk-ins").
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const WALKIN = { id: "", kind: "walk_in", source_id: "v1", name: "ZZ Walkin", phone: "9000000011",
                 last_seen: "2026-11-20", recent: { location: "Kondapur" } };
let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });

async function search(props, text) {
  jest.useFakeTimers();
  const div = document.createElement("div");
  document.body.appendChild(div);
  root = createRoot(div);
  await act(async () => { root.render(<CustomerResolver {...props} />); });
  const input = div.querySelector('[data-testid="customer-resolver-input"]');
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(input, text); input.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { jest.advanceTimersByTime(350); });
  jest.useRealTimers();
  await act(async () => { await Promise.resolve(); });
  return div;
}

test("asks for walk-ins only when told to, shows them as walk-ins and passes them on without a customer id", async () => {
  api.get.mockResolvedValue({ data: [WALKIN] });
  const onSelect = jest.fn();
  const div = await search({ onSelect, includeWalkIns: true }, "9000000011");
  expect(api.get).toHaveBeenCalledWith("/customers/search?q=9000000011&include_walkins=true", expect.anything());
  const row = div.querySelector('[data-testid="customer-resolver-walkin-v1"]');
  expect(row.textContent).toContain("Walk-in · 2026-11-20");
  expect(row.textContent).toContain("No customer record yet");
  await act(async () => { row.click(); });
  expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: "", name: "ZZ Walkin" }));
});

test("plain search (e.g. the referring customer) asks for customers only", async () => {
  api.get.mockResolvedValue({ data: [] });
  await search({ onSelect: jest.fn(), allowCreate: false }, "Ravi");
  expect(api.get).toHaveBeenCalledWith("/customers/search?q=Ravi", expect.anything());
});

// Regression (Log Visitor on an iPhone, 11 Dec 26): typing 9885216977 with a pause after "9885" sent two searches; the
// slower "9885" answer arrived last and replaced the right one, so the list showed other people's 9885… numbers.
test("an older search's answer arriving late never replaces the newer one", async () => {
  jest.useFakeTimers();
  const pending = {};
  api.get.mockImplementation((url) => new Promise((resolve) => { pending[decodeURIComponent(url.split("q=")[1].split("&")[0])] = resolve; }));
  const div = document.createElement("div");
  document.body.appendChild(div);
  root = createRoot(div);
  await act(async () => { root.render(<CustomerResolver onSelect={jest.fn()} includeWalkIns />); });
  const input = div.querySelector('[data-testid="customer-resolver-input"]');
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  const type = async (t) => {
    await act(async () => { setter.call(input, t); input.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { jest.advanceTimersByTime(400); });
  };
  await type("9885");
  await type("9885216977");
  jest.useRealTimers();
  await act(async () => { pending["9885216977"]({ data: [{ id: "c1", name: "Right Person", phone: "9885216977" }] }); });
  await act(async () => { pending["9885"]?.({ data: [{ id: "c2", name: "Wrong Person", phone: "9885878989" }] }); });
  expect(div.textContent).toContain("Right Person");
  expect(div.textContent).not.toContain("Wrong Person");
});

// Searching is quiet: it never brings up the full-screen loader over the form (lib/api.js `background`).
test("a search does not raise the full-screen loader", async () => {
  api.get.mockResolvedValue({ data: [] });
  await search({ onSelect: jest.fn() }, "9885216977");
  expect(api.get.mock.calls[0][1]).toEqual(expect.objectContaining({ background: true }));
});
