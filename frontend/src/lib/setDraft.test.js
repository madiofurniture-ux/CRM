import { commonName, draftSet, perSetQty } from "./setDraft";

test("how many of each piece go in one set", () => {
  expect(perSetQty([1, 2])).toEqual([1, 2]);
  expect(perSetQty([2, 4])).toEqual([1, 2]);
  expect(perSetQty([3, 3])).toEqual([1, 1]);
  expect(perSetQty([1, 0])).toEqual([1, 1]);
});

test("the set takes the name its pieces share", () => {
  expect(commonName(["Aria 3 seater sofa", "Aria 2 seater sofa"])).toBe("Aria");
  expect(commonName(["Milano Sofa 3-Seater", "milano sofa 1-seater"])).toBe("Milano Sofa");
  expect(commonName(["Bed", "Mattress"])).toBe("");
});

test("a 3+2 billed a line each becomes a set over the two pieces", () => {
  const d = draftSet([
    { sku: "MF-0700", name: "Aria 3 seater", qty: 1, mrp: 60000, category: "Sofa", division: "furniture" },
    { sku: "MF-0701", name: "Aria 2 seater", qty: 1, mrp: 45000 },
  ]);
  expect(d.name).toBe("Aria set");
  expect(d.category).toBe("Sofa");
  expect(d.components).toEqual([
    { sku: "MF-0700", qty: 1, label: "Aria 3 seater", name: "Aria 3 seater", mrp: 60000 },
    { sku: "MF-0701", qty: 1, label: "Aria 2 seater", name: "Aria 2 seater", mrp: 45000 },
  ]);
});
