import React, { act } from "react";
import { createRoot } from "react-dom/client";
import QuotationPanel from "./QuotationPanel";

jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
// react-router-dom's package exports are not resolvable by this Jest; a plain anchor is all the panel needs.
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
const mockPost = jest.fn();
jest.mock("@/lib/api", () => ({ __esModule: true, default: { post: (...a) => mockPost(...a) } }));

global.IS_REACT_ACT_ENVIRONMENT = true;

const board = (over = {}) => ({
  id: "b1", customer_id: "c1",
  quote_requests: [{ division: "Furniture", count: 2, needs_estimator: false, quote: null }, { division: "D&W", count: 1, needs_estimator: true, quote: null }],
  ...over,
});
const reply = (created = true) => ({
  data: { created, division: "Furniture", board: board({ quote_requests: [{ division: "Furniture", count: 2, quote: { id: "q1", quote_no: "Q-0001", status: "Draft", openable: true } }] }),
          quote: { id: "q1", quote_no: "Q-0001", status: "Draft", reasons: ["Quantities are not recorded on a moodboard: every line starts at 1."] } },
});

let host, root;
const mount = async (props) => {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<QuotationPanel canCreate onBoard={props.onBoard || jest.fn()} onReload={props.onReload || jest.fn()} board={props.board || board()} />); });
};
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const button = (label) => [...host.querySelectorAll("button")].find((b) => b.textContent.includes(label));
afterEach(() => { act(() => root.unmount()); host.remove(); mockPost.mockReset(); });

test("renders one row per division and the estimator note", async () => {
  await mount({});
  expect(host.querySelector('[data-testid="rq-Furniture"]')).toBeTruthy();
  expect(host.querySelector('[data-testid="rq-D&W"]').textContent).toMatch(/estimator confirms/);
});

test("success shows the quote reference, review reasons and a link to the draft", async () => {
  const onBoard = jest.fn();
  mockPost.mockResolvedValue(reply());
  await mount({ onBoard });
  await click(host.querySelector('[data-testid="rq-Furniture"] button'));
  expect(mockPost).toHaveBeenCalledWith("/moodboards/b1/request-quotation", { division: "Furniture" });
  const ok = host.querySelector('[data-testid="rq-success"]');
  expect(ok.textContent).toMatch(/Q-0001/);
  expect(ok.textContent).toMatch(/Quantities are not recorded/);
  expect(ok.querySelector("a").getAttribute("href")).toBe("/quotes/ws/q1");
  expect(onBoard).toHaveBeenCalled();
});

test("while a request is in flight every request button is disabled (no double submit)", async () => {
  let release;
  mockPost.mockReturnValue(new Promise((r) => { release = r; }));
  await mount({});
  const first = host.querySelector('[data-testid="rq-Furniture"] button');
  await click(first);
  expect(first.textContent).toMatch(/Creating draft/);
  expect(host.querySelector('[data-testid="rq-D&W"] button').disabled).toBe(true);
  await click(first);
  expect(mockPost).toHaveBeenCalledTimes(1);
  await act(async () => { release(reply()); });
});

test("a validation failure is explained and the retry works", async () => {
  mockPost.mockRejectedValueOnce({ response: { status: 400, data: { detail: "Link a customer to this moodboard first" } } });
  await mount({});
  await click(host.querySelector('[data-testid="rq-Furniture"] button'));
  expect(host.querySelector('[role="alert"]').textContent).toMatch(/Link a customer/);
  expect(button("Try again")).toBeUndefined();                       // a 400 is for the person to fix, not to resend
  mockPost.mockResolvedValueOnce(reply());
  await click(host.querySelector('[data-testid="rq-Furniture"] button'));
  expect(host.querySelector('[data-testid="rq-success"]')).toBeTruthy();
});

test("a dropped connection offers Try again, and a conflict reloads the board", async () => {
  const onReload = jest.fn();
  mockPost.mockRejectedValueOnce({});                                // no response: the network failed
  await mount({ onReload });
  await click(host.querySelector('[data-testid="rq-Furniture"] button'));
  expect(host.querySelector('[role="alert"]').textContent).toMatch(/Can't reach the server/);
  mockPost.mockResolvedValueOnce(reply(false));
  await click(button("Try again"));
  expect(host.querySelector('[data-testid="rq-success"]').textContent).toMatch(/Already drafted/);
  mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: { message: "A quotation for this board is already being made." } } } });
  act(() => root.unmount()); host.remove();
  await mount({ onReload, board: board() });
  await click(host.querySelectorAll('[data-testid="rq-Furniture"] button')[host.querySelectorAll('[data-testid="rq-Furniture"] button').length - 1]);
  expect(onReload).toHaveBeenCalled();
});

test("an existing draft shows its number and an Open link instead of a button; no customer blocks the request", async () => {
  await mount({ board: board({ quote_requests: [{ division: "Furniture", count: 1, quote: { id: "q9", quote_no: "Q-0009", status: "Draft", openable: true, board_changed: true } }] }) });
  expect(host.textContent).toMatch(/Q-0009/);
  expect(host.textContent).toMatch(/board changed after this quote was drafted/);
  expect(host.querySelector('a[href="/quotes/ws/q9"]')).toBeTruthy();
  act(() => root.unmount()); host.remove();
  await mount({ board: board({ customer_id: "" }) });
  expect(host.querySelector('[role="alert"]').textContent).toMatch(/Link a customer/);
  expect(host.querySelector('[data-testid="rq-Furniture"] button').disabled).toBe(true);
});

test("a board with only the customer's name (no phone, no customer record) can still request a quotation", async () => {
  mockPost.mockResolvedValue(reply());
  await mount({ board: board({ customer_id: "", customer_name: "Mrs Rao" }) });
  expect(host.querySelector('[role="alert"]')).toBeNull();
  const btn = host.querySelector('[data-testid="rq-Furniture"] button');
  expect(btn.disabled).toBe(false);
  await click(btn);
  expect(mockPost).toHaveBeenCalledWith("/moodboards/b1/request-quotation", { division: "Furniture" });
});

test("a board with neither a customer nor a name asks for one", async () => {
  await mount({ board: board({ customer_id: "", customer_name: "" }) });
  expect(host.querySelector('[role="alert"]').textContent).toMatch(/enter their name only/);
  expect(host.querySelector('[data-testid="rq-Furniture"] button').disabled).toBe(true);
});
