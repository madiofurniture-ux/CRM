// Kept apart from lib/gst.js (GST details on quotes and orders) so the two can change on their own. GST states as the e-way bill portal names them (backend/eway_bill.py GST_STATES), and the checks the server repeats.
export const GST_STATES = ["Jammu and Kashmir", "Himachal Pradesh", "Punjab", "Chandigarh", "Uttarakhand", "Haryana",
  "Delhi", "Rajasthan", "Uttar Pradesh", "Bihar", "Sikkim", "Arunachal Pradesh", "Nagaland", "Manipur", "Mizoram",
  "Tripura", "Meghalaya", "Assam", "West Bengal", "Jharkhand", "Odisha", "Chhattisgarh", "Madhya Pradesh", "Gujarat",
  "Dadra and Nagar Haveli and Daman and Diu", "Maharashtra", "Karnataka", "Goa", "Lakshadweep", "Kerala", "Tamil Nadu",
  "Puducherry", "Andaman and Nicobar Islands", "Telangana", "Andhra Pradesh", "Ladakh", "Other Territory"];

const CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";

/** "" when the GSTIN is well formed and its check character is right, otherwise what's wrong. */
export function gstinProblem(v) {
  const g = String(v || "").replace(/\s+/g, "").toUpperCase();
  if (!g) return "";
  if (!/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(g)) return "A GSTIN is 15 characters, like 36ABCDE1234F1Z5.";
  let sum = 0;
  for (let i = 0; i < 14; i += 1) {
    const p = CHARS.indexOf(g[i]) * (i % 2 ? 2 : 1);
    sum += Math.floor(p / 36) + (p % 36);
  }
  return CHARS[(36 - (sum % 36)) % 36] === g[14] ? "" : "This GSTIN's last character doesn't match; check for a typing mistake.";
}

export const pinProblem = (v) => (!v || /^[1-9][0-9]{5}$/.test(String(v).trim()) ? "" : "A PIN code is 6 digits.");
