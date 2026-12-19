// A product set drafted from pieces that came in one line each (docs/PRODUCT_SETS_AND_SAMPLES.md "Sets billed one
// piece per line"): a vendor bills the 3-seater and the 2-seater of a 3+2 as two lines, so they come into stock as two
// items, which is right (each piece is counted once). The set is then made over them, so the sofa sells as one line.

const gcd = (a, b) => (b ? gcd(b, a % b) : a);

/** How many of each piece go into one set, from how many of each arrived: 1 three-seater + 2 one-seaters = 1 and 2. */
export function perSetQty(received) {
  const q = (received || []).map((n) => Math.max(1, Math.round(Number(n) || 1)));
  const g = q.reduce((a, b) => gcd(a, b), q[0] || 1) || 1;
  return q.map((n) => n / g);
}

/** The words the pieces' names start with ("Aria 3 seater", "Aria 2 seater" → "Aria"), up to the first size word. */
export function commonName(names) {
  const lists = (names || []).map((n) => String(n || "").trim().split(/\s+/).filter(Boolean));
  if (!lists.length || lists.some((l) => !l.length)) return "";
  const out = [];
  for (let i = 0; i < lists[0].length; i += 1) {
    const w = lists[0][i];
    if (/\d|seater|seat\b/i.test(w)) break;
    if (!lists.every((l) => (l[i] || "").toLowerCase() === w.toLowerCase())) break;
    out.push(w);
  }
  return out.join(" ").replace(/[-,:]+$/, "").trim();
}

/** A new set for SetForm from stock pieces [{sku, name, qty, mrp, category, division}]. */
export function draftSet(pieces) {
  const rows = (pieces || []).filter((p) => p && p.sku);
  const each = perSetQty(rows.map((p) => p.qty));
  const base = commonName(rows.map((p) => p.name));
  const first = rows[0] || {};
  return {
    name: base ? `${base} set` : "",
    category: first.category || "Sofa",
    division: first.division || "furniture",
    components: rows.map((p, i) => ({ sku: p.sku, qty: each[i], label: p.name || p.sku, name: p.name || p.sku, mrp: p.mrp ?? null })),
  };
}
