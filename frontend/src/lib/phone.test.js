import { displayPhone, matchesSearch, phoneE164, phoneMatches, searchDigits, splitPhone, telHref, validatePhoneForCountry } from "./phone";

// Mirrors backend/tests/test_phone_numbers.py::test_split_phone (lifecycle.split_phone).
test.each([
  ["98765 43210", "+91", ["+91", "9876543210"]],
  ["+91 98765-43210", "+91", ["+91", "9876543210"]],
  ["09876543210", "+91", ["+91", "9876543210"]],
  ["919876543210", undefined, ["+91", "9876543210"]],
  ["0091 98765 43210", "+91", ["+91", "9876543210"]],
  ["+971 50 123 4567", "+91", ["+971", "501234567"]],
  ["971501234567", "+971", ["+971", "501234567"]],
  ["050 123 4567", "+971", ["+971", "501234567"]],
  ["+1 (415) 555-1234", "+91", ["+1", "4155551234"]],
  ["", "+44", ["+44", ""]],
])("splitPhone(%p, %p)", (raw, code, want) => {
  expect(splitPhone(raw, code)).toEqual(want);
});

test.each(["98765 / 97654 32109", "12345", "abc", "4023456789"])("splitPhone refuses %p", (raw) => {
  expect(splitPhone(raw, "+91")).toBeNull();
});

test("display and dial with the country code", () => {
  expect(displayPhone("9876543210")).toBe("+91 98765 43210");
  expect(displayPhone("+91 98765-43210", undefined)).toBe("+91 98765 43210");
  expect(displayPhone("501234567", "+971")).toBe("+971 501234567");
  expect(displayPhone("98765 / 97654")).toBe("98765 / 97654");          // unreadable: as stored
  expect(telHref("9876543210", null)).toBe("tel:+919876543210");
  expect(telHref("501234567", "+971")).toBe("tel:+971501234567");
  expect(phoneE164("12")).toBe("");
});

test("a number typed with another country's code keeps that code", () => {
  const v = validatePhoneForCountry("+971 50 123 4567", "+91");
  expect(v).toMatchObject({ valid: true, code: "+971", normalized: "+971501234567" });
  expect(validatePhoneForCountry("98765 43210", "+91")).toMatchObject({ valid: true, code: "+91", normalized: "9876543210" });
  expect(validatePhoneForCountry("12345", "+91").valid).toBe(false);
});

// jags 2026-12-07: "+91 85199 81203" didn't find an architect stored as "8519981203" (docs/PHONE_NUMBERS.md).
test.each(["+91 85199 81203", "85199 81203", "8519981203", "085199 81203", "+91 85199", "81203"])(
  "a search for %p finds the number however it was stored", (typed) => {
    for (const stored of ["8519981203", "+91 85199 81203", "+91-85199-81203", "918519981203"]) {
      expect(phoneMatches(stored, typed)).toBe(true);
    }
  });

test("searchDigits drops the country code, matchesSearch covers text and numbers", () => {
  expect(searchDigits("+91 85199 81203")).toBe("8519981203");
  expect(searchDigits("+91 85199")).toBe("85199");
  expect(searchDigits("0091 85199")).toBe("85199");
  expect(matchesSearch("", ["x"])).toBe(true);
  expect(matchesSearch("studio", ["ZZ Studio"], [])).toBe(true);
  expect(matchesSearch("+91 85199 81203", ["Mohan"], ["8519981203"])).toBe(true);
  expect(matchesSearch("+91 85199 81203", ["Mohan"], ["9000000000"])).toBe(false);
});
