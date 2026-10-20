import { expandLakhCroreShorthand } from "@/lib/format";

test("expands lakh shorthand to the real number", () => {
  expect(expandLakhCroreShorthand("10.1L")).toBe("1010000");
  expect(expandLakhCroreShorthand("1L")).toBe("100000");
  expect(expandLakhCroreShorthand("2.5 lakh")).toBe("250000");
});

test("expands crore shorthand to the real number", () => {
  expect(expandLakhCroreShorthand("1.2Cr")).toBe("12000000");
  expect(expandLakhCroreShorthand("1crore")).toBe("10000000");
});

test("is case-insensitive and tolerates a space before the suffix", () => {
  expect(expandLakhCroreShorthand("10.1l")).toBe("1010000");
  expect(expandLakhCroreShorthand("1.2 CR")).toBe("12000000");
});

test("a plain number passes through unchanged, commas stripped", () => {
  expect(expandLakhCroreShorthand("1010000")).toBe("1010000");
  expect(expandLakhCroreShorthand("10,10,000")).toBe("1010000");
  expect(expandLakhCroreShorthand("45.5")).toBe("45.5");
});

test("empty input returns an empty string", () => {
  expect(expandLakhCroreShorthand("")).toBe("");
  expect(expandLakhCroreShorthand(null)).toBe("");
  expect(expandLakhCroreShorthand(undefined)).toBe("");
});

test("an unrecognized suffix is left as-is, not silently dropped", () => {
  expect(expandLakhCroreShorthand("10K")).toBe("10K");
  expect(expandLakhCroreShorthand("abc")).toBe("abc");
});

test("negative values expand too", () => {
  expect(expandLakhCroreShorthand("-1.5L")).toBe("-150000");
});
