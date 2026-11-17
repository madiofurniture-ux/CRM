import { useCallback, useMemo } from "react";
import usePersistedState from "@/hooks/usePersistedState";

// Empty values go last whichever way a column is sorted. Text is compared the way a person counts: "AF-2611-9" before
// "AF-2611-10", capitals ignored. Numbers and ISO dates compare as themselves.
const blank = (v) => v == null || (typeof v === "string" && v.trim() === "");
const compare = (a, b) => {
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
};

/**
 * Click-to-sort column headers for a list. The server already sends every list newest-date first, then by document
 * number (lifecycle.LIST_ORDER); this lets a person re-order by any column, and remembers the choice per page.
 *
 *   const sorter = useTableSort("quotes", { date: { first: "desc" }, value: { first: "desc", get: (r) => r.value } });
 *   const shown = sorter.apply(filtered);          // no column chosen: the rows exactly as sent
 *   <SortTh sorter={sorter} k="date">Date</SortTh>
 *
 * `columns[key]`: `get(row)` (default row[key]), `first`: the direction of the first click ("asc" default; dates and
 * amounts read best newest / biggest first). Clicking again reverses, a third click goes back to the sent order.
 */
export default function useTableSort(page, columns = {}) {
  const [sort, setSort] = usePersistedState(`${page}.sort`, { key: "", dir: "asc" });

  const toggle = useCallback((key) => {
    const first = columns[key]?.first || "asc";
    const other = first === "asc" ? "desc" : "asc";
    setSort((s) => {
      if (s.key !== key) return { key, dir: first };
      if (s.dir === first) return { key, dir: other };
      return { key: "", dir: "asc" };
    });
  }, [columns, setSort]);

  const apply = useCallback((rows) => {
    if (!sort.key || !Array.isArray(rows)) return rows;
    const get = columns[sort.key]?.get || ((r) => r?.[sort.key]);
    const sign = sort.dir === "desc" ? -1 : 1;
    return rows
      .map((row, i) => ({ row, i, v: get(row) }))
      .sort((x, y) => {
        const bx = blank(x.v);
        const by = blank(y.v);
        if (bx || by) return bx && by ? x.i - y.i : bx ? 1 : -1;
        return compare(x.v, y.v) * sign || x.i - y.i;
      })
      .map((x) => x.row);
  }, [sort, columns]);

  return useMemo(() => ({ sort, toggle, apply }), [sort, toggle, apply]);
}
