// Stock per site on the list pages (docs/STOCK_SITES.md "Stock per site on an item"). Mirrors
// backend/stock_sites.by_site: other sites hold `site_stock`, pieces on a dispatched transfer are `in_transit`, and
// the main site holds the rest of `qty`.
const num = (v) => { const n = Number(v); return Number.isFinite(n) ? n : 0; };
const round3 = (n) => Math.round(n * 1000) / 1000;

export function mainSite(sites) {
  const list = Array.isArray(sites) ? sites : [];
  return list.find((s) => s.default) || list[0] || null;
}

/** [{site_id, name, qty, main}] for every site, main first. */
export function bySite(item, sites) {
  const home = mainSite(sites);
  if (!home) return [];
  const held = {};
  (item?.site_stock || []).forEach((r) => { held[r.site_id] = (held[r.site_id] || 0) + num(r.qty); });
  const others = Object.values(held).reduce((a, b) => a + b, 0);
  const rest = Math.max(0, num(item?.qty) - others - num(item?.in_transit));
  return [
    { site_id: home.id, name: home.name, qty: round3(rest), main: true },
    ...sites.filter((s) => s.id !== home.id).map((s) => ({ site_id: s.id, name: s.name, qty: round3(held[s.id] || 0), main: false })),
  ];
}

/** Pieces of one item at one site ("All" or blank = the item's whole qty). */
export function qtyAt(item, sites, siteId) {
  if (!siteId || siteId === "All") return num(item?.qty);
  const row = bySite(item, sites).find((r) => r.site_id === siteId);
  return row ? row.qty : 0;
}

/** "Kondapur 3 · Bollaram 2 · 1 on the way": only sites that hold something. */
export function siteSplitLabel(item, sites) {
  const parts = bySite(item, sites).filter((r) => r.qty > 0).map((r) => `${r.name} ${r.qty}`);
  const road = num(item?.in_transit);
  if (road > 0) parts.push(`${road} on the way`);
  return parts.join(" · ");
}
