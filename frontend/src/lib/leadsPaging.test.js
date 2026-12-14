import { cleanColumns, lastPage, leadsQuery, pageLabel, stageFacet } from "./leadsPaging";

const parse = (qs) => Object.fromEntries(new URLSearchParams(qs));

test("defaults ask for the first page of every lead and nothing else", () => {
  expect(parse(leadsQuery())).toEqual({ page: "1", size: "50" });
});

test("the list view, search, chips, filters and sort all go to the server", () => {
  const qs = parse(leadsQuery({
    page: 3, view: "mine_open", search: "  kavya ", stage: "Quoted", division: "D&W",
    columns: { name: "", value: { min: "1000", max: "" }, date: { from: "", to: "" }, reference: "Instagram" },
    custom: { budget: "", band: "High" }, sort: { key: "value", dir: "desc" },
  }));
  expect(qs).toEqual({
    page: "3", size: "50", view: "mine_open", q: "kavya", stage: "Quoted", division: "D&W",
    columns: JSON.stringify({ value: { min: "1000" }, reference: "Instagram" }),
    custom: JSON.stringify({ band: "High" }), sort: "value", dir: "desc",
  });
});

test("recently viewed sends the ids in the order opened; All chips are left out", () => {
  const qs = parse(leadsQuery({ view: "recent", recentIds: ["b", "a"], stage: "All", division: "All", facets: "stage" }));
  expect(qs).toEqual({ page: "1", size: "50", view: "recent", ids: "b,a", facets: "stage" });
});

test("page label, last page and board facets", () => {
  expect(pageLabel(2, 50, 4000)).toBe("51–100 of 4,000");
  expect(pageLabel(3, 50, 120)).toBe("101–120 of 120");
  expect(pageLabel(1, 50, 0)).toBe("No leads");
  expect(lastPage(50, 120)).toBe(3);
  expect(lastPage(50, 0)).toBe(1);
  expect(stageFacet([{ stage: "New", count: 2, value: 300 }], " new ")).toEqual({ stage: "New", count: 2, value: 300 });
  expect(stageFacet([], "Won")).toEqual({ count: 0, value: 0 });
  expect(cleanColumns({ a: "", b: { from: "", to: "2026-12-01" } })).toEqual({ b: { to: "2026-12-01" } });
});
