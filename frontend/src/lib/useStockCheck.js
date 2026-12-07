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

/** Names of the lines partly or wholly to order, for a message after saving. */
export function toOrderNames(lines, split, nameOf) {
  return (split || []).map((s, i) => (s && s.to_order > 0 ? `${nameOf(lines[i])} (${s.to_order} to order)` : null)).filter(Boolean);
}

/** A MAP or D&W quotation: its lines are specifications (finishes, openings), shown as options, not stock. */
export function isSpecDivision(division) {
  const d = String(division || "").trim().toLowerCase();
  return ["map", "d&w", "dw", "doors & windows", "doors and windows"].includes(d);
}
