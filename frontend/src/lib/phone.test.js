import { displayPhone, phoneE164, splitPhone, telHref, validatePhoneForCountry } from "./phone";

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
