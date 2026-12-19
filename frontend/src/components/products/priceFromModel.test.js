import { landingFrom, priceFromModel } from "./productText";

test("reads the full price in the model number", () => {
  expect(priceFromModel("MH25000WH", "")).toBe(25000);
  expect(priceFromModel("", "MH25,000 WH")).toBe(25000);
  expect(priceFromModel("", "Recliner MH 1,25,000 WH")).toBe(125000);
});

test("reads 1 to 3 digits as thousands", () => {
  expect(priceFromModel("", "Design 42")).toBe(42000);
  expect(priceFromModel("", "Design 42.5")).toBe(42500);
});

test("guesses nothing from sizes or long codes", () => {
  expect(priceFromModel("", "Triple Motorized with Back b")).toBe(0);
  expect(priceFromModel("", "Sofa 240 x 110")).toBe(0);
  expect(priceFromModel("AL-10425678", "")).toBe(0);
  expect(priceFromModel("", "")).toBe(0);
});

test("landing adds GST and transport", () => {
  expect(landingFrom(25000, 18, 1500)).toBe(31000);
  expect(landingFrom(25000, 0, 0)).toBe(25000);
  expect(landingFrom(0, 18, 1500)).toBe(0);
});
