import { useState, useRef } from "react";
import api from "@/lib/api";
import { Search, UserCheck } from "lucide-react";
import { displayPhone } from "@/lib/phone";

/**
 * Shared "does this customer already exist" lookup — Walk-in, Lead, and
 * Quotation creation all use this instead of rolling their own dedup check.
 * Search by phone (any typing: 9885162668, +91 98851 62668…) or name; picking a result calls onSelect(customer).
 * With `people`, someone on a lead / walk-in / contact card / quotation with no customer card yet is listed too
 * (kind lead / visitor / contact / quote, `id` ""): picking them fills the name and number, and the save links or
 * makes the customer (Salesforce duplicate matching across Accounts, Contacts and Leads).
 *
 * Usage: <CustomerResolver onSelect={(c) => prefillFrom(c)} onCreateNew={(query) => ...} />
 */
export default function CustomerResolver({ onSelect, onCreateNew, placeholder = "Search phone or name…", allowCreate = true, people = false }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  const [open, setOpen] = useState(false);
  const timer = useRef(null);

  const onChange = (v) => {
    setQ(v);
    clearTimeout(timer.current);
    if (v.trim().length < 1) { setResults([]); setOpen(false); return; }
    timer.current = setTimeout(async () => {
      try {
        // The literal query string is part of the cache key in lib/api.js's
        // GET cache — using axios's `params` instead would make every
        // search collide on the same cache entry ("/customers/search").
        const { data } = await api.get(`/customers/search?q=${encodeURIComponent(v.trim())}${people ? "&people=1" : ""}`);
        setResults(data);
        setOpen(true);
      } catch { setResults([]); }
    }, 300);
  };

  return (
    <div className="relative">
      <div className="flex items-center gap-2 px-3 py-2 rounded-lg border border-[var(--border)] bg-white">
        <Search size={14} className="text-[var(--ink-3)]" />
        <input
          value={q} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
          className="flex-1 outline-none text-sm bg-transparent"
          onFocus={() => results.length && setOpen(true)}
          data-testid="customer-resolver-input"
        />
      </div>
      {open && (
        <div className="absolute z-20 mt-1 w-full bg-white border border-[var(--border)] rounded-lg shadow-lg max-h-64 overflow-y-auto">
          {results.length === 0 && <div className="p-3 text-xs text-[var(--ink-3)]">{allowCreate ? "No matching customer — create new." : "No matching customer."}</div>}
          {results.map((c) => (
            <button
              key={c.id || `${c.kind}-${c.record_id}`} type="button"
              onClick={() => { onSelect(c.kind && c.kind !== "customer" ? { ...c, id: "" } : c); setOpen(false); setQ(c.name); }}
              className="w-full text-left px-3 py-2 hover:bg-[var(--surface-hover)] border-b border-[var(--border-light)] last:border-0 flex items-center justify-between gap-2"
              data-testid={`customer-resolver-${c.id || `${c.kind}-${c.record_id}`}`}
            >
              <div>
                <div className="text-sm font-medium text-[var(--ink)]">{c.name}</div>
                <div className="text-xs font-mono text-[var(--ink-3)]">{displayPhone(c.phone, c.phone_country_code)}</div>
                {c.matched_by && <div className="text-[10px] text-[var(--ink-3)]">Found by the number on a {c.matched_by.toLowerCase()}</div>}
              </div>
              {c.kind && c.kind !== "customer" ? (
                <div className="text-[10px] text-[var(--ink-3)] text-right shrink-0" data-testid={`customer-resolver-kind-${c.kind}`}>
                  <div className="font-semibold uppercase tracking-wide">{c.kind_label}</div>
                  <div>No customer card yet</div>
                </div>
              ) : (
              <div className="text-[10px] text-[var(--ink-3)] text-right shrink-0">
                <div className="font-semibold uppercase tracking-wide">{c.code || "Customer"}</div>
                <div>{c.project_count || 0} Projects</div>
                <div>{c.quote_count || 0} Quotes</div>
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
