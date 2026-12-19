import { landingFrom, priceFromModel } from "./productText";

test("reads the price right after MH", () => {
  expect(priceFromModel("MH25000WH", "")).toBe(25000);
  expect(priceFromModel("MH25000WH-2", "")).toBe(25000);
  expect(priceFromModel("", "MH25,000 WH")).toBe(25000);
  expect(priceFromModel("", "Recliner MH 1,25,000 WH")).toBe(125000);
});

test("reads the longest price-like number in the vendor code", () => {
  expect(priceFromModel("25000-2", "")).toBe(25000);
  expect(priceFromModel("RC 32500 TL", "Recliner 3+2")).toBe(32500);
});

test("never prices from the product name alone, sizes or long codes", () => {
  expect(priceFromModel("", "Recliner 3+2")).toBe(0);
  expect(priceFromModel("", "Design 42")).toBe(0);
  expect(priceFromModel("", "Triple Motorized with Back b")).toBe(0);
  expect(priceFromModel("240 x 110", "Sofa")).toBe(0);
  expect(priceFromModel("AL-10425678", "")).toBe(0);
  expect(priceFromModel("AL-42", "")).toBe(0);
  expect(priceFromModel("", "")).toBe(0);
});

test("landing adds GST and transport", () => {
  expect(landingFrom(25000, 18, 1500)).toBe(31000);
  expect(landingFrom(25000, 0, 0)).toBe(25000);
  expect(landingFrom(0, 18, 1500)).toBe(0);
});
