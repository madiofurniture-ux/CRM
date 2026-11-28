import { resultOrder } from "./rebrandPages";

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
