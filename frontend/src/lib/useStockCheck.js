import { useEffect, useMemo, useState } from "react";
import api from "@/lib/api";

/**
 * Live stock for a quotation being made (New Quotation, Store Walk, the workspace): for each line [{sku, qty}], how
 * much comes from stock and how much is to order (POST /quotes/stock-check, lc.stock_split). The same item on several
 * lines shares its stock. Returns an array in the lines' order: {available, from_stock, to_order} or null for a line
 * without a stock item. Nothing is reserved until the quotation becomes an order.
 */
export default function useStockCheck(lines, division = "") {
  // `division`: a MAP / D&W quotation's lines are specifications (finishes, openings), never checked against stock,
  // so the server answers null for them and no "to order" shows (docs/HYBRID_FULFILMENT.md).
  const key = useMemo(() => JSON.stringify([division || "",
    (lines || []).map((l) => [l.sku || "", Number(l.qty) || 0, l.behavior || ""])]), [lines, division]);
  const [split, setSplit] = useState([]);
  useEffect(() => {
    const [div, rows] = JSON.parse(key);
    if (!rows.some(([sku]) => sku)) { setSplit([]); return undefined; }
    setSplit([]);          // an answer for other lines / another division is never shown while the new one loads
    let alive = true;
    const t = setTimeout(() => {
      api.post("/quotes/stock-check", {
        ...(div ? { division: div } : {}),
        lines: rows.map(([sku, qty, behavior]) => ({ sku, qty, ...(behavior ? { behavior } : {}) })),
      })
        .then(({ data }) => { if (alive) setSplit(data.lines || []); })
        .catch(() => { if (alive) setSplit([]); });
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [key]);
  return split;
}

/** Stock lines asking for more pieces than are free to sell, e.g. "Teak chair (only 2 free)". The server refuses
 * such a quotation (docs/STOCK_FLOW.md "Never more than is free"); screens stop the save first with this list.
 * The extra pieces go on a separate line typed by hand, ordered from the vendor. */
export function toOrderNames(lines, split, nameOf) {
  const n = (x) => Number(Number(x || 0).toFixed(3));
  return (split || []).map((s, i) => (s && s.to_order > 0
    ? `${nameOf(lines[i])} (only ${n(Math.max(0, s.available))} free)` : null)).filter(Boolean);
}

/** The message that stops a save when lines ask for more than is free. */
export function overStockMessage(names) {
  return `Not enough stock: ${names.join(", ")}. Lower the quantity, or add the extra pieces as a separate line typed by hand so they are ordered from the vendor.`;
}

/** A MAP or D&W quotation: its lines are specifications (finishes, openings), shown as options, not stock. */
export function isSpecDivision(division) {
  const d = String(division || "").trim().toLowerCase();
  return ["map", "d&w", "dw", "doors & windows", "doors and windows"].includes(d);
}
