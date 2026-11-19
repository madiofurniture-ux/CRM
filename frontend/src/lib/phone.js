// Indian mobile number validation/normalization, mirroring the backend rule
// in backend/server.py::normalize_indian_phone. Kept in sync deliberately —
// this gives instant field-level feedback while the backend stays the source
// of truth (never rely on this alone).

const ALLOWED = /^\+?[0-9][0-9\s-]*$/;
const VALID_10 = /^[6-9]\d{9}$/;

// Returns { valid: boolean, normalized: string, message: string }
// normalized is the bare 10-digit form on success, "" for an empty input.
export function validateIndianPhone(raw) {
  const s = String(raw || "").trim();
  if (!s) return { valid: true, normalized: "", message: "" };

  if (!ALLOWED.test(s)) {
    return { valid: false, normalized: "", message: "Only digits, spaces, - and a leading + are allowed." };
  }
  let digits = s.replace(/[\s-]/g, "").replace(/^\+/, "");
  if (digits.length === 12 && digits.startsWith("91")) digits = digits.slice(2);

  if (!VALID_10.test(digits)) {
    return {
      valid: false,
      normalized: "",
      message: "Enter a valid 10-digit Indian mobile number starting with 6, 7, 8 or 9 (e.g. 9876543210 or +919876543210).",
    };
  }
  return { valid: true, normalized: digits, message: "" };
}

export function formatIndianPhone(digits) {
  const s = String(digits || "");
  return VALID_10.test(s) ? `+91 ${s.slice(0, 5)} ${s.slice(5)}` : s;
}

// Country codes offered beside every phone number (components/PhoneField.jsx). "+91" (India) is the default; a
// stored code that isn't listed is still shown. Gulf and neighbouring countries first: where MADIO's NRI customers are.
export const COUNTRY_CODES = [
  { code: "+91", label: "+91 India" },
  { code: "+971", label: "+971 UAE" },
  { code: "+966", label: "+966 Saudi Arabia" },
  { code: "+974", label: "+974 Qatar" },
  { code: "+968", label: "+968 Oman" },
  { code: "+965", label: "+965 Kuwait" },
  { code: "+973", label: "+973 Bahrain" },
  { code: "+1", label: "+1 US/Canada" },
  { code: "+44", label: "+44 UK" },
  { code: "+61", label: "+61 Australia" },
  { code: "+64", label: "+64 New Zealand" },
  { code: "+65", label: "+65 Singapore" },
  { code: "+60", label: "+60 Malaysia" },
  { code: "+49", label: "+49 Germany" },
  { code: "+33", label: "+33 France" },
  { code: "+31", label: "+31 Netherlands" },
  { code: "+353", label: "+353 Ireland" },
  { code: "+977", label: "+977 Nepal" },
  { code: "+94", label: "+94 Sri Lanka" },
  { code: "+880", label: "+880 Bangladesh" },
];

/** The field a phone field's country code is kept in: `phone` -> `phone_country_code`. */
export const countryCodeKey = (key) => `${key}_country_code`;

/** A number as people read it: "+91 98765 43210", or "+971 501234567" for another country. */
export function displayPhone(digits, code = "+91") {
  const c = String(code || "+91").trim() || "+91";
  if (c === "+91") return formatIndianPhone(digits);
  return digits ? `${c} ${digits}` : "";
}

const LOOSE_DIGITS = /^\d{6,14}$/;

// Mirrors backend/lifecycle.py::normalize_phone_for_country: +91 keeps the
// strict Indian-mobile rule above; any other code only checks for a
// reasonable run of digits, since international formats vary too widely to
// validate precisely client-side (the backend is still the source of truth).
// Returns { valid: boolean, normalized: string, message: string }.
export function validatePhoneForCountry(raw, countryCode) {
  const code = String(countryCode || "+91").trim() || "+91";
  if (code === "+91") return validateIndianPhone(raw);

  const s = String(raw || "").trim();
  if (!s) return { valid: true, normalized: "", message: "" };
  const digits = s.replace(/[\s-]/g, "").replace(/^\+/, "");
  if (!LOOSE_DIGITS.test(digits)) {
    return { valid: false, normalized: "", message: `Enter a valid phone number for ${code} (6-14 digits).` };
  }
  return { valid: true, normalized: digits, message: "" };
}
