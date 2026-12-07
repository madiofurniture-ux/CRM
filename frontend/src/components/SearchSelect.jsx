import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Plus, X } from "lucide-react";
import { matchesSearch } from "@/lib/phone";

/**
 * A searchable dropdown for picking one item from an existing list — used by
 * Visitors' "Reference" (Architects) and "Attended by" (Staff) fields so both
 * reuse the same already-loaded data instead of a plain text input.
 *
 * options: [{ id, label, sub }]   sub is optional secondary text (firm/type…)
 * value:   the selected id (or "" for none)
 * onChange(id, option)
 * onCreate(searchTerm)  optional — when given, a "+ Create …" row is pinned to
 *                       the bottom of the list and hands back whatever was
 *                       typed, so the caller can prefill an inline sub-form.
 * createLabel           noun for that row when nothing has been typed yet.
 * id / ariaLabel / ariaDescribedBy / disabled   passed to the button, so a <label htmlFor> and help text reach it.
 */
export default function SearchSelect({ options, value, onChange, placeholder = "Search…", emptyLabel = "No matches", testId, onCreate, createLabel = "Entry",
  id, ariaLabel, ariaDescribedBy, disabled = false }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const rootRef = useRef(null);

  useEffect(() => {
    const onDoc = (e) => { if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);

  const selected = useMemo(() => options.find((o) => o.id === value) || null, [options, value]);

  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    if (!s) return options;
    // "+91 85199 81203" finds a number shown as "8519981203" in the line under a name (and the other way round).
    return options.filter((o) => matchesSearch(s, [o.label, o.sub], [o.sub, o.phone]));
  }, [options, q]);

  return (
    <div className="relative" ref={rootRef}>
      <button
        type="button"
        id={id}
        disabled={disabled}
        aria-label={ariaLabel}
        aria-describedby={ariaDescribedBy}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)] flex items-center justify-between gap-2 text-left disabled:opacity-60 disabled:cursor-not-allowed"
        data-testid={testId}
      >
        <span className={selected ? "truncate" : "truncate text-[var(--ink-3)]"}>
          {selected ? selected.label : placeholder}
        </span>
        <span className="flex items-center gap-1 shrink-0">
          {selected && !disabled && (
            <X
              size={13}
              className="text-[var(--ink-3)] hover:text-[var(--ink)]"
              onClick={(e) => { e.stopPropagation(); onChange("", null); }}
            />
          )}
          <ChevronDown size={14} className="text-[var(--ink-3)]" />
        </span>
      </button>

      {open && (
        <div className="absolute z-20 mt-1 w-full bg-white border border-[var(--border)] rounded-lg shadow-lg max-h-64 overflow-hidden flex flex-col">
          <input
            autoFocus
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Type to search…"
            className="px-3 py-2 text-sm border-b border-[var(--border-light)] outline-none"
          />
          <div className="overflow-y-auto">
            {filtered.length === 0 && (
              <div className="px-3 py-3 text-xs text-[var(--ink-3)]">{emptyLabel}</div>
            )}
            {filtered.map((o) => (
              <button
                type="button"
                key={o.id}
                onClick={() => { onChange(o.id, o); setOpen(false); setQ(""); }}
                className={`w-full text-left px-3 py-2 text-sm hover:bg-[var(--surface-2)] ${o.id === value ? "bg-[var(--brand-soft)]" : ""}`}
              >
                <div className="font-medium text-[var(--ink)] truncate">{o.label}</div>
                {o.sub && <div className="text-[11px] text-[var(--ink-3)] truncate">{o.sub}</div>}
              </button>
            ))}
          </div>
          {onCreate && (
            // Pinned outside the scroll area so it stays reachable no matter
            // how long the list is.
            <button
              type="button"
              onClick={() => { const term = q.trim(); setOpen(false); setQ(""); onCreate(term); }}
              className="shrink-0 w-full text-left px-3 py-2 text-sm border-t border-[var(--border-light)] text-[var(--brand)] hover:bg-[var(--surface-2)] flex items-center gap-1.5"
              data-testid={testId ? `${testId}-create` : undefined}
            >
              <Plus size={13} className="shrink-0" />
              <span className="truncate">{q.trim() ? `Create “${q.trim()}”` : `New ${createLabel}`}</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
}
