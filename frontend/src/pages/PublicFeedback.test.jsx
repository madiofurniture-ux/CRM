import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PublicFeedback from "./PublicFeedback";

jest.mock("@/lib/api", () => ({ __esModule: true, API: "/api", default: {} }));
jest.mock("react-router-dom", () => ({ useParams: () => ({ token: "fb_abcdefghijklmnopqrstu" }) }), { virtual: true });
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; });
const $ = (s) => document.querySelector(s);

test("the customer picks stars, sends once, and a happy customer is offered the Google review link", async () => {
  const replies = [{ customer: "ZZ", company: "ZZ Co", logo_url: "", project: "PRJ-1", answered: false },
                   { customer: "ZZ", company: "ZZ Co", answered: true, rating: 5, google_review_url: "https://g.page/r/zz" }];
  global.fetch = jest.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve(replies.shift()) }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<PublicFeedback />); });
  expect(document.body.textContent).toContain("Hi ZZ, how did we do?");
  expect($("[data-testid=feedback-send]").disabled).toBe(true);
  await act(async () => { $("[data-testid=feedback-star-5]").click(); });
  await act(async () => { $("[data-testid=feedback-send]").click(); });
  const [url, init] = global.fetch.mock.calls[1];
  expect(url).toBe("/api/public/feedback/fb_abcdefghijklmnopqrstu");
  expect(JSON.parse(init.body)).toEqual({ rating: 5, comment: "" });
  expect($("[data-testid=feedback-google]").getAttribute("href")).toBe("https://g.page/r/zz");
});
