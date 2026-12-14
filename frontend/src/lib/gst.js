// GST details on quotations and sales orders (backend/gst_details.py, docs/GST_DETAILS.md). The server checks and
// completes every value; this mirrors its rules so the form can say what's wrong before a save.

export const GST_TYPES = ["Unregistered", "Registered", "Composition", "SEZ", "Export"];
export const NEEDS_GSTIN = ["Registered", "Composition", "SEZ"];
export const ALWAYS_IGST = ["SEZ", "Export"];

// GST state codes, as the GST portal and the NIC e-way bill use them.
export const STATES = [
  ["01", "Jammu and Kashmir"], ["02", "Himachal Pradesh"], ["03", "Punjab"], ["04", "Chandigarh"], ["05", "Uttarakhand"],
  ["06", "Haryana"], ["07", "Delhi"], ["08", "Rajasthan"], ["09", "Uttar Pradesh"], ["10", "Bihar"], ["11", "Sikkim"],
  ["12", "Arunachal Pradesh"], ["13", "Nagaland"], ["14", "Manipur"], ["15", "Mizoram"], ["16", "Tripura"],
  ["17", "Meghalaya"], ["18", "Assam"], ["19", "West Bengal"], ["20", "Jharkhand"], ["21", "Odisha"], ["22", "Chhattisgarh"],
  ["23", "Madhya Pradesh"], ["24", "Gujarat"], ["26", "Dadra and Nagar Haveli and Daman and Diu"], ["27", "Maharashtra"],
  ["29", "Karnataka"], ["30", "Goa"], ["31", "Lakshadweep"], ["32", "Kerala"], ["33", "Tamil Nadu"], ["34", "Puducherry"],
  ["35", "Andaman and Nicobar Islands"], ["36", "Telangana"], ["37", "Andhra Pradesh"], ["38", "Ladakh"],
  ["97", "Other Territory"], ["96", "Other Country"],
];
const OLD_CODES = { 25: "26", 28: "37" };
const CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const GSTIN_RE = /^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

export const cleanGstin = (v) => String(v || "").replace(/[\s-]+/g, "").toUpperCase();

export function stateOfGstin(gstin) {
  const g = cleanGstin(gstin);
  const code = OLD_CODES[g.slice(0, 2)] || g.slice(0, 2);
  return (STATES.find(([c]) => c === code) || [])[1] || "";
}

export const stateCode = (name) => (STATES.find(([, n]) => n === name) || [])[0] || "";

/** "" when the GSTIN reads right (shape, state code, check character), else what's wrong. */
export function gstinProblem(gstin) {
  const g = cleanGstin(gstin);
  if (!g) return "";
  if (g.length !== 15) return `A GSTIN has 15 characters; this one has ${g.length}.`;
  if (!GSTIN_RE.test(g)) return "This isn't a GSTIN: it should read like 36ABCDE1234F1Z5.";
  if (!stateOfGstin(g)) return `${g.slice(0, 2)} isn't a GST state code.`;
  let total = 0;
  for (let i = 0; i < 14; i += 1) {
    const p = CHARS.indexOf(g[i]) * (i % 2 ? 2 : 1);
    total += Math.floor(p / 36) + (p % 36);
  }
  if (CHARS[(36 - (total % 36)) % 36] !== g[14]) return "This GSTIN doesn't pass its check: a character is probably mistyped.";
  return "";
}

/** The GST in a total as the invoice will show it. */
export function gstSplit(taxTotal, isIgst) {
  const tax = Math.round((Number(taxTotal) || 0) * 100) / 100;
  if (isIgst) return { cgst: 0, sgst: 0, igst: tax };
  const cgst = Math.round((tax / 2) * 100) / 100;
  return { cgst, sgst: Math.round((tax - cgst) * 100) / 100, igst: 0 };
}

/** What the form would save, checked the way the server checks it: { problem } or { patch }. */
export function checkGstForm(form) {
  const gstin = cleanGstin(form.gstin);
  const type = form.gst_type || (gstin ? "Registered" : "Unregistered");
  const problem = gstinProblem(gstin);
  if (problem) return { problem };
  if (type === "Unregistered" && gstin) return { problem: "An unregistered buyer has no GSTIN. Choose Registered, or clear the GSTIN." };
  if (NEEDS_GSTIN.includes(type) && !gstin) return { problem: `A ${type} buyer needs their GSTIN.` };
  if (type === "Export" && gstin) return { problem: "An export buyer has no Indian GSTIN." };
  if (type !== "Export" && form.place_of_supply === "Other Country") return { problem: "Other Country is for an export only." };
  return { patch: { gst_type: type, gstin, gst_legal_name: String(form.gst_legal_name || "").trim(), place_of_supply: form.place_of_supply || "" } };
}

// The GST rate on a quotation is shown only at the standard 18% (backend gst_details.shows_rate, docs/GST_DETAILS.md
// "GST rate on quotations"): a lower rate was negotiated, so the quotation shows the GST in rupees without the %.
export const STANDARD_QUOTE_RATE = 18;
const quoteRate = (pct) => (pct === null || pct === undefined || pct === "" || Number.isNaN(Number(pct)) ? STANDARD_QUOTE_RATE : Number(pct));
export const showsQuoteRate = (pct) => Math.abs(quoteRate(pct) - STANDARD_QUOTE_RATE) < 0.005;
/** "GST (18%)" at the standard rate, plain "GST" at any other. */
export const quoteGstLabel = (pct) => (showsQuoteRate(pct) ? `GST (${STANDARD_QUOTE_RATE}%)` : "GST");
