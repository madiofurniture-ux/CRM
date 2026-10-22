import { useEffect, useMemo, useState } from "react";
import api from "@/lib/api";

/**
 * Live stock for a quotation being made (New Quotation, Store Walk, the workspace): for each line [{sku, qty}], how
 * much comes from stock and how much is to order (POST /quotes/stock-check, lc.stock_split). The same item on several
 * lines shares its stock. Returns an array in the lines' order: {available, from_stock, to_order} or null for a line
 * without a stock item. Nothing is reserved until the quotation becomes an order.
 */
export default function useStockCheck(lines) {
  const key = useMemo(() => JSON.stringify((lines || []).map((l) => [l.sku || "", Number(l.qty) || 0])), [lines]);
  const [split, setSplit] = useState([]);
  useEffect(() => {
    const pairs = JSON.parse(key);
    if (!pairs.some(([sku]) => sku)) { setSplit([]); return undefined; }
    let alive = true;
    const t = setTimeout(() => {
      api.post("/quotes/stock-check", { lines: pairs.map(([sku, qty]) => ({ sku, qty })) })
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
