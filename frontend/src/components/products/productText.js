import { inrFull } from "@/lib/format";

/** A division's short brand tag from its brand name: "Madio Furniture" → MF,
 * "Madio Doors & Windows" → MDW; MAP stays MAP. */
export function brandTag(division, brand) {
  if (String(division || "").toUpperCase() === "MAP") return "MAP";
  const words = String(brand || division || "").replace(/[—–-]/g, " ").split(/\s+/).filter((w) => /^[A-Za-z]/.test(w));
  return words.map((w) => w[0].toUpperCase()).join("").slice(0, 4) || String(division || "").slice(0, 3).toUpperCase();
}

const SIZE_LINE = /^\s*(?:overall\s+)?(?:size|dimensions?|dims?)\b\s*[:：\-=]*\s*/i;

/** The product's size: its own field, else the size line of its specification. */
export function dimsOf(item) {
  if (item?.dimensions) return item.dimensions;
  const line = (item?.features || []).find((f) => SIZE_LINE.test(f));
  return line ? line.replace(SIZE_LINE, "").trim() : "";
}

/** The specification without its size line (the size has a field of its own;
 * the server writes "Size: …" back as the first line). */
export const withoutSizeLines = (features) => (features || []).filter((f) => !SIZE_LINE.test(f));

/** wa.me number: Indian 10-digit numbers get the 91 country code. */
/** The number WhatsApp wants: digits with the country code. `code` is the record's phone_country_code (default +91
 * India: a bare 10-digit number, or one with a leading 0, gets 91); a number already carrying its code passes through. */
export function waNumber(phone, code = "+91") {
  const d = String(phone || "").replace(/\D/g, "");
  const cc = String(code || "+91").replace(/\D/g, "") || "91";
  if (!d) return "";
  if (cc !== "91") return d.startsWith(cc) && d.length > 10 ? d : `${cc}${d.replace(/^0+/, "")}`;
  if (d.length === 10) return `91${d}`;
  if (d.length === 11 && d.startsWith("0")) return `91${d.slice(1)}`;
  return d;
}

export const waHref = (phone, text, code) => `https://wa.me/${waNumber(phone, code)}?text=${encodeURIComponent(text)}`;

const madeToOrder = (item) => `Made to order${item?.lead_time ? `, ${item.lead_time.replace(/^made[\s-]*to[\s-]*order[,;\s-]*/i, "")}` : ""}`
  .replace(/,\s*$/, "");

/** The message a customer gets about one product. */
export function productMessage({ client, item, brand }) {
  const dims = dimsOf(item);
  const price = Number(item?.mrp) ? inrFull(item.mrp) : "on request";
  return [
    `Hello${client ? ` ${client}` : ""}, here are the details for the ${item.name} (Code: ${item.sku})${brand ? ` from ${brand}` : ""}.`,
    dims ? `Dimensions: ${dims}.` : "",
    `Price: ${price} (${madeToOrder(item)}).`,
    "Please let us know if you would like to proceed with customized finishes or 3D render kits.",
  ].filter(Boolean).join(" ");
}

// "Dining Table 240 × 110 cm" already says its size; "240 × 110 × 75 cm" again would be noise.
const sizeIn = (name, dims) => {
  const n = String(dims || "").match(/\d+(?:\.\d+)?/g) || [];
  return n.length >= 2 && new RegExp(`${n[0]}\\s*[x×*]\\s*${n[1]}`, "i").test(String(name || ""));
};

/** The estimate for several products: one line each, and the total. */
export function estimateMessage({ client, lines, brand, terms }) {
  const total = lines.reduce((t, l) => t + (Number(l.item.mrp) || 0) * (Number(l.qty) || 0), 0);
  const rows = lines.map((l, i) => {
    const each = Number(l.item.mrp) || 0;
    const dims = dimsOf(l.item);
    return `${i + 1}. ${l.item.name} (${l.item.sku})${dims && !sizeIn(l.item.name, dims) ? `, ${dims}` : ""}: ` +
      `${l.qty} × ${each ? inrFull(each) : "price on request"}` + (each && l.qty > 1 ? ` = ${inrFull(each * l.qty)}` : "");
  });
  // Stock and catalogue prices are before GST; the quotation adds it. A vendor's "GST included" terms text is
  // never repeated to the customer.
  const own = /\bgst\b/i.test(terms || "") ? "" : terms;
  const said = `prices before GST, GST extra${own ? `; ${own}` : ""}`;
  return [
    `Hello${client ? ` ${client}` : ""}, here is your estimate${brand ? ` from ${brand}` : ""}:`,
    ...rows,
    `Total: ${inrFull(total)} (${said}; made to order).`,
    "Please let us know if you would like to proceed, or if you'd like customized finishes or 3D render kits.",
  ].join("\n");
}

/**
 * A price some vendors build into the model number. Milano Homes'
 * "MH25000WH" (or "MH25,000 WH", "MH25000WH-2") is ₹25,000 before GST.
 * Reads the number right after "MH" in the code or the name; else the
 * longest 4-to-7-digit number in the vendor code alone (Indian commas
 * allowed). A product name never gives a price on its own ("Recliner 3+2"),
 * and sizes or long codes give 0, so nothing is guessed.
 */
const PRICE_NUM = /\d{1,3}(?:,\d{2,3})+|\d+/g;
export const priceFromModel = (code, name) => {
  for (const text of [code, name]) {
    const m = String(text || "").match(/(?:^|[^a-z])MH\s*-?\s*(\d{1,3}(?:,\d{2,3})+|\d{4,7})(?!\d)/i);
    if (m) return Number(m[1].replace(/,/g, ""));
  }
  const c = String(code || "");
  if (/\d\s*[x×*]\s*\d/i.test(c)) return 0;          // a size, not a price
  const nums = (c.match(PRICE_NUM) || []).map((n) => n.replace(/,/g, "")).filter((n) => /^\d{4,7}$/.test(n));
  if (!nums.length) return 0;
  return Number(nums.reduce((a, n) => (n.length > a.length ? n : a)));
};

/** Landing price from a price before GST: + GST % + transport per piece, rounded to the rupee. */
export const landingFrom = (price, gstPct, transport) =>
  price > 0 ? Math.round(price * (1 + (Number(gstPct) || 0) / 100) + (Number(transport) || 0)) : 0;
