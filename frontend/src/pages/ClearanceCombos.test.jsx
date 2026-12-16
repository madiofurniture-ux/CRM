import { ageText } from "./ClearanceCombos";

test("stock age reads in staff words", () => {
  expect(ageText(0)).toBe("Age not recorded");
  expect(ageText(20)).toBe("20 days in store");
  expect(ageText(95)).toBe("3 months in store");
  expect(ageText(400)).toBe("1 yr 1 mo in store");
});
