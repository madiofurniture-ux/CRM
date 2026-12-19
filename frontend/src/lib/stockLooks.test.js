import { colourOf, finishOf, counts, suggestions } from "./stockLooks";

test("an item's own colour and finish come first, tidied", () => {
  expect(colourOf({ colour: "  dark GREY ", name: "Walnut table" })).toBe("Dark Grey");
  expect(finishOf({ finish: "pu", material_finish: "Matte" })).toBe("PU");
});

test("older items are read from their material, then their name", () => {
  expect(colourOf({ material_finish: "Walnut veneer, matte", name: "Grey sofa" })).toBe("Walnut");
  expect(finishOf({ material_finish: "Walnut veneer, matte" })).toBe("Matte");
  expect(finishOf({ material_finish: "Teak veneer" })).toBe("Veneer");
  expect(colourOf({ name: "3 seater sofa - Off White fabric" })).toBe("Off White");
  expect(finishOf({ name: "Dining table high gloss" })).toBe("High Gloss");
  expect(colourOf({ name: "Gray recliner" })).toBe("Grey");
  expect(colourOf({ name: "Recliner" })).toBe("");
  expect(finishOf(null)).toBe("");
});

test("counts and suggestions for the filters and the form", () => {
  const rows = [{ colour: "Grey" }, { name: "grey sofa" }, { name: "Bed" }];
  expect(counts(rows, "colour")).toEqual({ Grey: 2, "": 1 });
  const s = suggestions(rows, "colour");
  expect(s[0]).toBe("Grey");
  expect(s.filter((x) => x === "Grey").length).toBe(1);
  expect(s).toContain("Off White");
  expect(s).not.toContain("Gray");
});
