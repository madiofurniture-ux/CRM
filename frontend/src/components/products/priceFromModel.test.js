import { priceFromModel } from "./productText";

test("reads a price in thousands from the model number", () => {
  expect(priceFromModel("", "Design 42")).toBe(42000);
  expect(priceFromModel("MH-55", "Recliner")).toBe(55000);
  expect(priceFromModel("", "Design 42.5")).toBe(42500);
});

test("guesses nothing when the number isn't a short price", () => {
  expect(priceFromModel("", "Triple Motorized with Back b")).toBe(0);
  expect(priceFromModel("", "Sofa 240 x 110")).toBe(0);
  expect(priceFromModel("AL-1042R", "")).toBe(0);
  expect(priceFromModel("", "")).toBe(0);
});
