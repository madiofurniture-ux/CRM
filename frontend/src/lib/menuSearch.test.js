import { isTyping, recentIds, recentPages, recordVisit, searchMenu } from "./menuSearch";

const groups = [
  { label: "Sales", items: [{ id: "leads", label: "Leads", to: "/leads" }, { id: "quotes", label: "Quotations", to: "/quotes" }] },
  { label: "Stock & Purchasing", items: [{ id: "goods-receipts", label: "Goods Receipts", to: "/goods-receipts" }, { id: "leads", label: "Leads", to: "/leads" }] },
  { label: "People & Admin", items: [{ id: "payroll", label: "Payroll", to: "/payroll" }] },
];

afterEach(() => window.localStorage.clear());

test("finds pages by name and by the words people use, with the section they sit in", () => {
  expect(searchMenu(groups, "quo").map((h) => [h.id, h.group])).toEqual([["quotes", "Sales"]]);
  expect(searchMenu(groups, "grn").map((h) => h.id)).toEqual(["goods-receipts"]);
  expect(searchMenu(groups, "salary").map((h) => h.id)).toEqual(["payroll"]);
  expect(searchMenu(groups, "l")).toEqual([]);                              // one letter is too little to search on
});

test("a page listed under two sections shows once", () => {
  expect(searchMenu(groups, "leads").map((h) => h.id)).toEqual(["leads"]);
});

test("recent pages: newest first, no repeats, at most six, Home left out, only pages still allowed", () => {
  ["leads", "quotes", "leads", "dashboard", "payroll"].forEach(recordVisit);
  expect(recentIds()).toEqual(["payroll", "leads", "quotes"]);
  ["a", "b", "c", "d", "e"].forEach(recordVisit);
  expect(recentIds()).toHaveLength(6);
  window.localStorage.clear();
  ["gone", "quotes"].forEach(recordVisit);
  expect(recentPages(groups).map((p) => p.id)).toEqual(["quotes"]);
});

test("a broken saved list reads as empty", () => {
  window.localStorage.setItem("madio.nav.recent", "{not json");
  expect(recentIds()).toEqual([]);
});

test("'/' types normally inside fields", () => {
  expect(isTyping(document.createElement("input"))).toBe(true);
  expect(isTyping(document.createElement("textarea"))).toBe(true);
  expect(isTyping(document.createElement("button"))).toBe(false);
  expect(isTyping(null)).toBe(false);
});
