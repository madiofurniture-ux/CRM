import { Link } from "react-router-dom";

/** items: [{label, to?}]; the last one is the current page. */
export default function Breadcrumbs({ items = [], className = "" }) {
  if (!items.length) return null;
  return (
    <nav aria-label="Breadcrumb" className={className}>
      <ol className="flex flex-wrap items-center gap-1.5 text-xs text-[var(--color-text-muted)]">
        {items.map((it, i) => {
          const last = i === items.length - 1;
          return (
            <li key={`${it.label}-${i}`} className="flex items-center gap-1.5">
              {it.to && !last ? <Link to={it.to} className="hover:text-[var(--color-primary)] hover:underline">{it.label}</Link>
                : <span aria-current={last ? "page" : undefined} className={last ? "font-medium text-[var(--color-text)]" : ""}>{it.label}</span>}
              {!last && <span aria-hidden="true">/</span>}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
