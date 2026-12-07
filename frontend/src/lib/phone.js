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

const CODES_LONGEST_FIRST = COUNTRY_CODES.map((x) => x.code).sort((a, b) => b.length - a.length);

/**
 * A typed number as [country code, national digits], or null when it can't be read. Mirrors
 * backend/lifecycle.py::split_phone (the server stays the source of truth): spaces / dashes / brackets dropped; a
 * number typed with its own "+<code>" or "00<code>" keeps that code; +91 folds 91… / 0… onto the 10-digit mobile.
 */
export function splitPhone(raw, countryCode = "+91") {
  let code = String(countryCode || "+91").trim() || "+91";
  if (!code.startsWith("+")) code = `+${code}`;
  const s = String(raw ?? "").trim();
  if (!s) return [code, ""];
  if (!/^(\+|00)?[0-9(][0-9\s().-]*$/.test(s)) return null;
  const intl = s.startsWith("+") || s.startsWith("00");
  let d = s.replace(/\D/g, "");
  if (s.startsWith("00")) d = d.slice(2);
  if (intl) {
    const fits = (c) => d.startsWith(c.slice(1)) && d.length - c.length + 1 >= 6;
    if (!fits(code)) code = CODES_LONGEST_FIRST.find(fits) || code;
    if (fits(code)) d = d.slice(code.length - 1);
  }
  if (code === "+91") {
    if (d.length === 12 && d.startsWith("91")) d = d.slice(2);
    else if (d.length === 11 && d.startsWith("0")) d = d.slice(1);
    return VALID_10.test(d) ? [code, d] : null;
  }
  const own = code.slice(1);
  if (!intl && d.startsWith(own) && d.length > 10 && d.length - own.length >= 6) d = d.slice(own.length);
  if (d.startsWith("0") && d.length > 6) d = d.replace(/^0+/, "");
  return /^\d{6,14}$/.test(d) ? [code, d] : null;
}

/** "+919876543210" (E.164), or "" when the stored number can't be read. */
export function phoneE164(phone, code = "+91") {
  const p = splitPhone(phone, code);
  return p && p[1] ? `${p[0]}${p[1]}` : "";
}

/** A tel: link that dials from anywhere (country code included); the raw digits as a fallback. */
export function telHref(phone, code = "+91") {
  const e = phoneE164(phone, code);
  if (e) return `tel:${e}`;
  const d = String(phone ?? "").replace(/[^\d+]/g, "");
  return d ? `tel:${d}` : "";
}

/** A number as people read it: "+91 98765 43210", or "+971 501234567" for another country; as stored when it can't
 *  be read (say two numbers in one field). */
export function displayPhone(digits, code = "+91") {
  const raw = String(digits ?? "").trim();
  if (!raw) return "";
  const p = splitPhone(raw, code);
  if (!p) return raw;
  const [c, d] = p;
  if (c === "+91") return formatIndianPhone(d);
  return `${c} ${d}`;
}

// Mirrors backend/lifecycle.py::split_phone: +91 keeps the strict Indian-mobile rule above; any other code checks
// for a reasonable run of digits (the backend is still the source of truth). A number typed with another country's
// "+<code>" in front is valid: `code` names that country, and `normalized` keeps the "+<code>" so the server stores
// that code with it. Returns { valid, normalized, code, message }.
export function validatePhoneForCountry(raw, countryCode) {
  const code = String(countryCode || "+91").trim() || "+91";
  const s = String(raw || "").trim();
  if (!s) return { valid: true, normalized: "", code, message: "" };
  const p = splitPhone(s, code);
  if (p) return { valid: true, normalized: p[0] === code ? p[1] : `${p[0]}${p[1]}`, code: p[0], message: "" };
  if (code === "+91") return { ...validateIndianPhone(s), code };
  return { valid: false, normalized: "", code, message: `Enter a valid phone number for ${code} (6-14 digits).` };
}

/** Does the stored phone `stored` hold what was typed in a search box? By digits, however either was typed:
 *  "9885162668", "+91 98851 62668" and "098851-62668" all match one another (the last ten digits of a full number;
 *  a part of a number from four digits). Same rule as the server's search (lifecycle.phone_regex). */
export function phoneMatches(stored, query) {
  const q = searchDigits(query);
  if (q.length < 4) return false;
  return String(stored || "").replace(/\D/g, "").includes(q);
}

/** The digits of what was typed in a search box, ready to look for inside stored numbers (mirrors
 *  backend lifecycle.search_digits): a full number keeps its last ten digits ("+91 85199 81203" → "8519981203"), and a
 *  part typed with the country code in front loses it ("+91 85199" → "85199"), since a number saved without its code
 *  holds no "91" to match. */
export function searchDigits(query) {
  const text = String(query || "").trim();
  let d = text.replace(/\D/g, "");
  if (d.length > 10) return d.slice(-10);
  if (text.startsWith("0091")) d = d.slice(4);
  else if (text.startsWith("+91")) d = d.slice(2);
  else if (d.length === 11 && d.startsWith("0")) d = d.slice(1);
  return d;
}

/** One rule for every list's search box: `query` is found in any of `texts` (any case), or — when it holds four or
 *  more digits — in any of `phones` by digits, however either number was typed ("+91 85199 81203", "85199 81203",
 *  "8519981203" alike). An empty query matches everything. */
export function matchesSearch(query, texts = [], phones = []) {
  const q = String(query || "").trim().toLowerCase();
  if (!q) return true;
  if (texts.some((v) => String(v ?? "").toLowerCase().includes(q))) return true;
  return phones.some((p) => phoneMatches(p, q));
}
