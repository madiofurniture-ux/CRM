import { useState, useRef, useEffect } from "react";
import { latestOnly, peopleSearchUrl, searchReady } from "@/lib/peopleSearch";
import { Search, UserCheck } from "lucide-react";
import { displayPhone } from "@/lib/phone";

/**
 * Shared "does this customer already exist" lookup — Walk-in, Lead, and
 * Quotation creation all use this instead of rolling their own dedup check.
 * Search by phone or name; picking a result calls onSelect(customer).
 *
 * Usage: <CustomerResolver onSelect={(c) => prefillFrom(c)} onCreateNew={(query) => ...} />
 */
// includeWalkIns: also list people known only from a walk-in or a lead (no customer record yet, `id` ""). Picking one
// fills the form; the caller makes the customer on save (docs/VISITOR_TO_LEAD.md "Returning walk-ins").
export default function CustomerResolver({ onSelect, onCreateNew, placeholder = "Search phone or name…", allowCreate = true,
                                           includeWalkIns = false }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  const [open, setOpen] = useState(false);
  const [searching, setSearching] = useState(false);
  const timer = useRef(null);
  // Newest search only (lib/peopleSearch.js): an older, slower answer never replaces the list for what's typed now.
  const line = useRef(null);
  if (!line.current) line.current = latestOnly();
  useEffect(() => () => { clearTimeout(timer.current); line.current.cancel(); }, []);

  const onChange = (v) => {
    setQ(v);
    clearTimeout(timer.current);
    if (!searchReady(v)) { line.current.cancel(); setResults([]); setOpen(false); setSearching(false); return; }
    setSearching(true);
    timer.current = setTimeout(async () => {
      try {
        // The literal query string is part of the cache key in lib/api.js's GET cache, so the same search typed again
        // is answered at once.
        const { data, stale } = await line.current.run(peopleSearchUrl(v, { includeWalkIns }));
        if (stale) return;
        setResults(data || []);
        setOpen(true);
        setSearching(false);
      } catch { setResults([]); setSearching(false); }
    }, 250);
  };

  return (
    <div className="relative">
      <div className="flex items-center gap-2 px-3 py-2 rounded-lg border border-[var(--border)] bg-white">
        <Search size={14} className="text-[var(--ink-3)]" />
        <input
          value={q} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
          className="flex-1 outline-none text-sm bg-transparent"
          onFocus={() => results.length && setOpen(true)}
          data-testid="customer-resolver-input" autoComplete="off"
        />
        {searching && <span className="text-[11px] text-[var(--ink-3)] shrink-0" aria-live="polite" data-testid="customer-resolver-searching">Searching…</span>}
      </div>
      {open && (
        <div className="absolute z-20 mt-1 w-full bg-white border border-[var(--border)] rounded-lg shadow-lg max-h-64 overflow-y-auto">
          {results.length === 0 && <div className="p-3 text-xs text-[var(--ink-3)]">{allowCreate ? "No matching customer — create new." : "No matching customer."}</div>}
          {results.map((c) => (
            <button
              key={c.id || `${c.kind}-${c.source_id}`} type="button"
              onClick={() => { onSelect(c); setOpen(false); setQ(c.name); }}
              className="w-full text-left px-3 py-2 hover:bg-[var(--surface-hover)] border-b border-[var(--border-light)] last:border-0 flex items-center justify-between gap-2"
              data-testid={c.id ? `customer-resolver-${c.id}` : `customer-resolver-walkin-${c.source_id}`}
            >
              <div>
                <div className="text-sm font-medium text-[var(--ink)]">{c.name}</div>
                <div className="text-xs font-mono text-[var(--ink-3)]">{displayPhone(c.phone, c.phone_country_code)}</div>
                {c.matched_by && <div className="text-[10px] text-[var(--ink-3)]">Found by the number on a {c.matched_by.toLowerCase()}</div>}
              </div>
              {c.id ? (
                <div className="text-[10px] text-[var(--ink-3)] text-right shrink-0">
                  <div>{c.project_count || 0} Projects</div>
                  <div>{c.quote_count || 0} Quotes</div>
                </div>
              ) : (
                <div className="text-[10px] text-[var(--ink-3)] text-right shrink-0" data-testid="customer-resolver-walkin-tag">
                  <div className="font-medium text-[var(--brand)]">{c.kind === "lead" ? "Lead" : "Walk-in"}{c.last_seen ? ` · ${String(c.last_seen).slice(0, 10)}` : ""}</div>
                  <div>No customer record yet</div>
                </div>
              )}
            </button>
          ))}
          {allowCreate && <button
            type="button"
            onClick={() => { onCreateNew?.(q.trim()); setOpen(false); }}
            className="w-full text-left px-3 py-2 text-xs text-[var(--brand)] font-medium hover:bg-[var(--surface-hover)] flex items-center gap-1.5"
            data-testid="customer-resolver-create-new"
          >
            <UserCheck size={12} /> None of these — create new customer
          </button>}
        </div>
      )}
    </div>
  );
}
