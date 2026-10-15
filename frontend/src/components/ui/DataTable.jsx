import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import Pagination from "@/components/ui/Pagination";

const cmp = (a, b) => {
  if (a == null && b == null) return 0;
  if (a == null) return 1;
  if (b == null) return -1;
  return typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
};

/**
 * A readable data table: sortable headers (aria-sort, a real button), client-side or server-side paging, and the four states every
 * list needs: loading skeleton, error with retry, empty, and rows. The wrapper scrolls sideways on a narrow screen instead of
 * breaking the page. Nothing here fetches or authorises anything: it shows the rows it is given.
 *
 * columns: [{ key, label, sortable?, sortValue?(row), render?(row), align?: "right", className? }]
 * Sorting is client-side unless `sort` and `onSortChange` are given. Paging is client-side with `pageSize`; give `total`, `page`
 * and `onPageChange` for server-side paging.
 */
export default function DataTable({
  columns, rows = [], rowKey = (r) => r.id, caption, captionHidden = true, loading = false, error = "", onRetry,
  empty = { title: "Nothing here yet" }, sort, onSortChange, pageSize, page, total, onPageChange, onRowClick, className = "",
}) {
  const [own, setOwn] = useState({ key: "", dir: "asc" });
  const [ownPage, setOwnPage] = useState(1);
  const active = sort || own;
  const setSort = (key) => {
    const next = { key, dir: active.key === key && active.dir === "asc" ? "desc" : "asc" };
    (onSortChange || setOwn)(next);
    if (!onPageChange) setOwnPage(1);
  };

  const sorted = useMemo(() => {
    if (onSortChange || !active.key) return rows;
    const col = columns.find((c) => c.key === active.key);
    const val = (r) => (col?.sortValue ? col.sortValue(r) : r[active.key]);
    const out = [...rows].sort((a, b) => cmp(val(a), val(b)));
    return active.dir === "desc" ? out.reverse() : out;
  }, [rows, active.key, active.dir, columns, onSortChange]);

  const serverPaged = typeof total === "number" && onPageChange;
  const cur = serverPaged ? page : ownPage;
  const count = serverPaged ? total : sorted.length;
  const shown = serverPaged || !pageSize ? sorted : sorted.slice((cur - 1) * pageSize, cur * pageSize);

  if (error) return <ErrorState title="Couldn't load this list" hint={error} onRetry={onRetry} />;

  return (
    <div className={className}>
      <div className="overflow-x-auto rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] shadow-[var(--shadow-card)]"
           role="region" aria-label={caption || "Data table"} tabIndex={0}>
        <table className="w-full text-sm text-left">
          {caption && <caption className={captionHidden ? "sr-only" : "text-left p-3 font-semibold"}>{caption}</caption>}
          <thead>
            <tr>
              {columns.map((c) => {
                const on = active.key === c.key;
                return (
                  <th key={c.key} scope="col" aria-sort={on ? (active.dir === "asc" ? "ascending" : "descending") : c.sortable ? "none" : undefined}
                      className={`px-4 py-2.5 ${c.align === "right" ? "text-right" : ""} ${c.className || ""}`}>
                    {c.sortable ? (
                      <button type="button" onClick={() => setSort(c.key)} className="inline-flex items-center gap-1 font-semibold hover:text-[var(--color-text)]">
                        {c.label}
                        {on ? (active.dir === "asc" ? <ArrowUp size={12} aria-hidden="true" /> : <ArrowDown size={12} aria-hidden="true" />) : <ChevronsUpDown size={12} className="opacity-50" aria-hidden="true" />}
                      </button>
                    ) : c.label}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody aria-busy={loading || undefined}>
            {loading && Array.from({ length: Math.min(pageSize || 5, 6) }, (_, i) => (
              <tr key={`sk${i}`} aria-hidden="true">
                {columns.map((c) => <td key={c.key} className="px-4 py-3"><div className="h-4 rounded bg-[var(--color-surface-muted)] animate-pulse" /></td>)}
              </tr>
            ))}
            {!loading && shown.map((r) => (
              <tr key={rowKey(r)} onClick={onRowClick ? () => onRowClick(r) : undefined} className={onRowClick ? "cursor-pointer" : ""}>
                {columns.map((c) => (
                  <td key={c.key} className={`px-4 py-3 text-[var(--color-text)] ${c.align === "right" ? "text-right tabular-nums" : ""} ${c.className || ""}`}>
                    {c.render ? c.render(r) : r[c.key]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {!loading && count === 0 && <EmptyState title={empty.title} hint={empty.hint} icon={empty.icon} />}
      </div>
      {pageSize && !loading && count > pageSize && (
        <Pagination className="mt-3" page={cur} pageSize={pageSize} total={count} onPage={(n) => (serverPaged ? onPageChange(n) : setOwnPage(n))} />
      )}
    </div>
  );
}
