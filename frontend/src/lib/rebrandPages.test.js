import { brochureProblem, rebrandError, resultOrder } from "./rebrandPages";

test("our cover and back cover take the places of theirs", () => {
  const look = { cover: { on: true, picture: "i5", replace: true }, back: { on: true, picture: "i9", replace: true } };
  expect(resultOrder(5, [], look)).toEqual([0, 1, 2, 3, 4]);
  expect(resultOrder(5, [2], look)).toEqual([0, 1, 3, 4]);
});

test("an added cover comes before their own, and no look keeps the pages as they are", () => {
  const look = { cover: { on: true, picture: "i5", replace: false }, back: { on: false } };
  expect(resultOrder(3, [], look)).toEqual(["cover", 0, 1, 2]);
  expect(resultOrder(3, [1], null)).toEqual([0, 2]);
});

test("a one-page brochure keeps its page and gains our back cover after it", () => {
  const look = { cover: { on: false }, back: { on: true, picture: "i1", replace: true } };
  expect(resultOrder(1, [], look)).toEqual([0, "back"]);
});

test("a brochure the server would refuse is turned away first, with the reason", () => {
  expect(brochureProblem({ name: "a.pdf", size: 1000, pages: 12 })).toBe("");
  expect(brochureProblem({ name: "a.pdf", size: 74.3 * 1024 * 1024, pages: 12 }))
    .toMatch(/^This brochure is 74\.3 MB; up to 50\.0 MB can be read/);
  expect(brochureProblem({ name: "a.pdf", size: 1000, pages: 96 })).toMatch(/^This brochure has 96 pages; up to 80/);
  expect(brochureProblem({ name: "a.pdf", size: 1000, pages: null })).toBe("");
  expect(brochureProblem({ name: "a.pdf", size: 1000, locked: true })).toMatch(/locked with a password/);
  expect(brochureProblem({ name: "a.docx", size: 1000 })).toMatch(/as a PDF/);
});

test("a failed read shows the server's reason, never a bare status code", () => {
  const refused = { response: { status: 400, data: { detail: "This brochure has 96 pages; up to 80 can be rebranded at once." } } };
  expect(rebrandError(refused, "Couldn't read the brochure")).toMatch(/96 pages/);
  expect(rebrandError({ response: { status: 502, data: "<html>" } }, "Couldn't read the brochure"))
    .toBe("Couldn't read the brochure (error 502).");
  expect(rebrandError({ code: "ECONNABORTED" }, "Couldn't read the brochure")).toMatch(/took too long/);
  expect(rebrandError({ message: "Network Error" }, "Couldn't read the brochure")).toMatch(/couldn't be reached/);
});
