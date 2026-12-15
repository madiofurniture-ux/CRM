/**
 * Where a scanned price-tag code opens (docs/PRICE_TAGS.md "Where a scan opens"). Pure, so it is tested alone.
 *  - quote: Store Walk with the product added (sales);
 *  - stock: the stock item's own page (store and stock staff);
 *  - choose: the person can do both and hasn't picked one on this phone;
 *  - missing: stock-only and no stock item has this code;
 *  - none: neither grant.
 */
export const SCAN_PREF_KEY = "madio.scanTarget";

export function scanTarget({ canQuote, canStock, itemId, saved }) {
  if (!canQuote && !canStock) return "none";
  if (canQuote && !canStock) return "quote";
  if (canStock && !canQuote) return itemId ? "stock" : "missing";
  if (!itemId) return "quote";                       // a vendor-catalogue (MV) code or an unknown one: quoting only
  if (saved === "quote" || saved === "stock") return saved;
  return "choose";
}

export function readScanPref() {
  try { return window.localStorage.getItem(SCAN_PREF_KEY) || ""; } catch { return ""; }
}
export function saveScanPref(value) {
  try {
    if (value) window.localStorage.setItem(SCAN_PREF_KEY, value);
    else window.localStorage.removeItem(SCAN_PREF_KEY);
  } catch { /* private mode */ }
}

/** The product code in a scan: a price tag's QR holds `<app>/scan/<code>`; a barcode holds the code itself. */
export function codeFromScan(raw) {
  const v = String(raw || "").trim();
  const m = v.match(/\/scan\/([^/?#]+)/);
  if (!m) return v;
  try { return decodeURIComponent(m[1]); } catch { return m[1]; }
}
