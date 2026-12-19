import { EVERYDAY, isEveryday, myRegulars, recordUse, splitEveryday } from "./menuUse";
import { NAV } from "./nav";

const DAY = 86400000;
afterEach(() => window.localStorage.clear());

test("every everyday page is a real menu page", () => {
  const ids = new Set(NAV.map((n) => n.id));
  [...EVERYDAY].forEach((id) => expect(ids.has(id)).toBe(true));
});

test("a page counts once a day, and becomes a regular on its third day in 30", () => {
  const t0 = Date.UTC(2026, 11, 1, 10);
  recordUse("eway-bills", t0);
  recordUse("eway-bills", t0 + 3600000);                                    // same day: still one
  recordUse("eway-bills", t0 + DAY);
  expect(myRegulars(t0 + DAY).has("eway-bills")).toBe(false);
  recordUse("eway-bills", t0 + 5 * DAY);
  expect(myRegulars(t0 + 5 * DAY).has("eway-bills")).toBe(true);
  expect(myRegulars(t0 + 31 * DAY).has("eway-bills")).toBe(false);          // a month later it drops back
});

test("old pages are forgotten and bad stored data is ignored", () => {
  const t0 = Date.UTC(2026, 11, 1);
  recordUse("pnl", t0);
  recordUse("leads", t0 + 40 * DAY);
  expect(Object.keys(JSON.parse(window.localStorage.getItem("madio.nav.use")))).toEqual(["leads"]);
  window.localStorage.setItem("madio.nav.use", "not json");
  expect(myRegulars().size).toBe(0);
  recordUse("leads");
  expect(Object.keys(JSON.parse(window.localStorage.getItem("madio.nav.use")))).toEqual(["leads"]);
  recordUse(undefined);
});

test("splitEveryday keeps menu order, always lists the current page, and never leaves a section empty", () => {
  const items = [{ id: "quotes" }, { id: "quote-followups" }, { id: "leads" }, { id: "quote-builder" }];
  expect(splitEveryday(items)).toEqual({ main: [{ id: "quotes" }, { id: "leads" }], more: [{ id: "quote-followups" }, { id: "quote-builder" }] });
  expect(splitEveryday(items, { currentId: "quote-builder" }).main.map((i) => i.id)).toEqual(["quotes", "leads", "quote-builder"]);
  expect(splitEveryday(items, { regulars: new Set(["quote-followups"]) }).more.map((i) => i.id)).toEqual(["quote-builder"]);
  const rare = [{ id: "pnl" }, { id: "project-pnl" }];
  expect(splitEveryday(rare)).toEqual({ main: rare, more: [] });
  expect(isEveryday("pnl")).toBe(false);
});
