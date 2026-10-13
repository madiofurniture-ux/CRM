// Small helpers shared by the Architect Studio screens.

/** A readable message from an API failure (detail may be text or {message}). */
export function errText(e, fallback = "Something went wrong. Please try again.") {
  const d = e?.response?.data?.detail;
  if (typeof d === "string" && d) return d;
  if (d && typeof d.message === "string") return d.message;
  if (Array.isArray(d) && d[0]?.msg) return d[0].msg;
  if (!e?.response) return "Can't reach the server. Check the connection and retry.";
  return fallback;
}

export const isConflict = (e) => e?.response?.status === 409;

/** One id per form opening, so a double click or a retry creates one board. */
export function requestId() {
  try {
    if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  } catch { /* fall through */ }
  return `r${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;
}

// Per-browser conveniences only (never the source of truth); every access is guarded.
export function readLocal(key, fallback) {
  try {
    const v = window.localStorage.getItem(key);
    return v ? JSON.parse(v) : fallback;
  } catch { return fallback; }
}
export function writeLocal(key, value) {
  try { window.localStorage.setItem(key, JSON.stringify(value)); } catch { /* private window etc. */ }
}

export const RECENT_KEY = "studio.recent";
export const ACTIVE_BOARD_KEY = "studio.activeBoard";

export function pushRecent(p) {
  const list = readLocal(RECENT_KEY, []).filter((x) => x.sku !== p.sku);
  list.unshift({ sku: p.sku, name: p.name, division: p.division });
  writeLocal(RECENT_KEY, list.slice(0, 8));
}

export const money = (n) =>
  typeof n === "number" ? `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 0 })}` : "";

export function variantText(v) {
  return ["finish", "colour", "material", "size"].map((k) => v?.[k]).filter(Boolean).join(" · ");
}

// ── Slice 4: attributes, filters, pictures, datasheets ────────────────────────────────────────────

const DIVISION_KEYS = { "d&w": "D&W", dw: "D&W", "doors & windows": "D&W", "doors and windows": "D&W", map: "MAP", furniture: "Furniture" };

/** The schema key ("Furniture" | "D&W" | "MAP") for a division name as the catalogue spells it. */
export function schemaKey(division) {
  return DIVISION_KEYS[String(division || "").trim().toLowerCase()] || "";
}

/** The catalogue query for the page's URL parameters. It is the URL string itself (lib/api's GET cache is keyed by the
 * URL and ignores `params`), repeated keys stay repeated ("any of"). */
export function productQuery(sp, page, pageSize) {
  const out = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
  for (const [k, v] of sp.entries()) if (v !== "") out.append(k, v);
  return `/studio/products?${out.toString()}`;
}

export const BASE_PARAMS = ["q", "division", "category"];
export const attributeParams = (sp) => [...sp.keys()].filter((k) => !BASE_PARAMS.includes(k));

/** A stored attribute value as text, or "" when there is nothing worth showing. */
export function formatAttr(value, kind) {
  if (value === null || value === undefined || value === "" || (Array.isArray(value) && !value.length)) return "";
  if (kind === "bool") return value ? "Yes" : "No";
  if (kind === "mm") return `${Number(value).toLocaleString("en-IN", { maximumFractionDigits: 1 })} mm`;
  return Array.isArray(value) ? value.join(", ") : String(value);
}

/** The attributes of a product that have a value, with their labels, in the schema's order. */
export function attributeRows(schema, division, attributes) {
  const fields = (schema || {})[schemaKey(division)] || [];
  return fields
    .map((f) => ({ key: f.key, label: f.label, text: formatAttr((attributes || {})[f.key], f.kind) }))
    .filter((r) => r.text);
}

const IMAGE_EXT = [".jpg", ".jpeg", ".png", ".webp"];
const IMAGE_MIME = ["image/jpeg", "image/png", "image/webp"];

/** Cheap checks before a picture is sent (the server checks the real contents again). "" = fine. */
export function checkImageFile(file, limits = {}) {
  if (!file) return "Choose a picture.";
  const name = String(file.name || "").toLowerCase();
  if (!IMAGE_EXT.some((e) => name.endsWith(e)) || /[\\/]/.test(name)) return "Use a JPG, PNG or WEBP picture.";
  if (file.type && !IMAGE_MIME.includes(file.type)) return "Use a JPG, PNG or WEBP picture.";
  if (!file.size) return "That file is empty.";
  const max = (limits.image_mb || 8) * 1024 * 1024;
  if (file.size > max) return `That picture is too large (${limits.image_mb || 8} MB at most).`;
  return "";
}

const DOC_EXT = [".pdf", ".png", ".jpg", ".jpeg", ".webp"];
export function checkDocFile(file, limits = {}) {
  if (!file) return "Choose a file.";
  const name = String(file.name || "").toLowerCase();
  if (!DOC_EXT.some((e) => name.endsWith(e)) || /[\\/]/.test(name)) return "Use a PDF, PNG, JPG or WEBP file.";
  if (!file.size) return "That file is empty.";
  const max = (limits.document_mb || 20) * 1024 * 1024;
  if (file.size > max) return `That file is too large (${limits.document_mb || 20} MB at most).`;
  return "";
}

export const fileSize = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round((n || 0) / 1024))} KB`);
