import { ChevronLeft, ChevronRight } from "lucide-react";

/** Previous / next with the range shown ("1–25 of 130"). `page` is 1-based. */
export default function Pagination({ page, pageSize, total, onPage, className = "" }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  const btn = "inline-flex items-center gap-1 min-h-[36px] px-3 rounded-[var(--radius-md)] border border-[var(--color-border)] text-sm font-medium bg-[var(--color-surface)] hover:bg-[var(--color-surface-muted)] disabled:opacity-40 disabled:cursor-not-allowed";
  return (
    <nav aria-label="Pagination" className={`flex flex-wrap items-center justify-between gap-2 text-sm text-[var(--color-text-muted)] ${className}`}>
      <span aria-live="polite">{from}–{to} of {total}</span>
      <div className="flex items-center gap-2">
        <button type="button" className={btn} disabled={page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft size={14} aria-hidden="true" /> Previous</button>
        <span>Page {page} of {pages}</span>
        <button type="button" className={btn} disabled={page >= pages} onClick={() => onPage(page + 1)}>Next <ChevronRight size={14} aria-hidden="true" /></button>
      </div>
    </nav>
  );
}
