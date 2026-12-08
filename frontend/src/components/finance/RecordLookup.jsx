import { useEffect, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import api from "@/lib/api";

// What a spend can be for (Salesforce lookup to Project / Quote / Order). Overhead = no link.
export const LINK_KINDS = [
  ["", "Overhead"],
  ["project", "Project"],
  ["quote", "Quotation"],
  ["sale", "Sales order"],
];
export const LINK_FIELD = { project: "project_id", quote: "quote_id", sale: "sale_id" };

/** A lookup field: pick the kind (Project / Quotation / Sales order), then search by number or customer
 * (GET /finance/link-lookup). `value` = { kind, id, label }. */
export default function RecordLookup({ value, onChange, fallbackLabel = "Overhead (no project)", testId = "record-lookup" }) {
  const kind = value?.kind || "";
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(false);
  const timer = useRef(null);

  useEffect(() => {
    if (!kind || value?.id) return undefined;
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      api.get(`/finance/link-lookup?type=${kind}&q=${encodeURIComponent(q.trim())}`, { skipCache: true })
        .then(({ data }) => setRows(Array.isArray(data) ? data : [])).catch(() => setRows([]));
    }, 220);
    return () => clearTimeout(timer.current);
  }, [kind, q, value?.id]);

  const pickKind = (k) => { setQ(""); setRows([]); onChange({ kind: k, id: "", label: "" }); setOpen(!!k); };

  return (
    <div data-testid={testId}>
      <div className="flex flex-wrap gap-1.5 mb-2" role="radiogroup" aria-label="Spent for">
        {LINK_KINDS.map(([k, label]) => (
          <button type="button" key={k || "none"} role="radio" aria-checked={kind === k} onClick={() => pickKind(k)}
            data-testid={`${testId}-kind-${k || "none"}`}
            className={`px-2.5 py-1 rounded-full text-xs border ${kind === k ? "bg-[var(--brand)] text-white border-[var(--brand)]" : "border-[var(--border)] text-[var(--ink-2)]"}`}>
            {k ? label : fallbackLabel}
          </button>
        ))}
      </div>
      {kind && value?.id && (
        <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-[var(--brand)] bg-[var(--brand-soft)] text-sm" data-testid={`${testId}-picked`}>
          <span className="truncate">{value.label}</span>
          <button type="button" aria-label="Change" onClick={() => { onChange({ kind, id: "", label: "" }); setOpen(true); }}><X size={14} /></button>
        </div>
      )}
      {kind && !value?.id && (
        <div className="relative">
          <Search size={14} className="absolute left-3 top-2.5 text-[var(--ink-3)]" aria-hidden="true" />
          <input value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
            placeholder={`Search ${LINK_KINDS.find(([k]) => k === kind)[1].toLowerCase()} by number or customer`}
            className="w-full pl-8 pr-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid={`${testId}-search`}
            aria-label="Search records" />
          {open && (
            <ul className="mt-1 max-h-52 overflow-y-auto rounded-lg border border-[var(--border)] bg-white shadow-sm" role="listbox">
              {rows.map((r) => (
                <li key={r.id}>
                  <button type="button" role="option" aria-selected="false" className="w-full text-left px-3 py-2 text-sm hover:bg-[var(--surface-hover)]"
                    onClick={() => { onChange({ kind, id: r.id, label: r.label }); setOpen(false); }} data-testid={`${testId}-option`}>
                    <div className="truncate">{r.label}</div>
                    {r.sub && <div className="text-[11px] text-[var(--ink-3)] truncate">{r.sub}</div>}
                  </button>
                </li>
              ))}
              {rows.length === 0 && <li className="px-3 py-2 text-xs text-[var(--ink-3)]">Nothing found yet — type a number or name.</li>}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
