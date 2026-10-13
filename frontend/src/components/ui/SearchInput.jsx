import { Search, X } from "lucide-react";

/** A labelled search box with a clear button. Controlled: pass `value` and `onChange(text)`. */
export default function SearchInput({ value, onChange, label = "Search", placeholder = "Search", className = "", ...rest }) {
  return (
    <label className={`relative block ${className}`}>
      <span className="sr-only">{label}</span>
      <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)] pointer-events-none" aria-hidden="true" />
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
             className="w-full min-h-[40px] pl-9 pr-9 rounded-[var(--radius-md)] border border-[var(--color-border-strong,var(--color-border))] bg-[var(--color-surface)] text-sm text-[var(--color-text)] placeholder:text-[var(--color-text-muted)]" {...rest} />
      {value ? (
        <button type="button" onClick={() => onChange("")} aria-label="Clear search" className="absolute right-1.5 top-1/2 -translate-y-1/2 p-1.5 rounded text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)]"><X size={14} /></button>
      ) : null}
    </label>
  );
}
