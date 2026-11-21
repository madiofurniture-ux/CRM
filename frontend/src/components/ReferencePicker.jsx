import { useEffect, useId, useRef, useState } from "react";
import api from "@/lib/api";

const KIND = { partner: "Referral partner", architect: "Architect", customer: "Customer", staff: "Staff", contact: "Referrer" };

/** Reference on a lead: who referred them. Type to search the company's referral partners, architects, customers,
 * staff and referrer contacts (GET /leads/reference-options) and pick one, which links the record; or keep the typed
 * text for a campaign or handle (typing again drops the link). `value` = { reference, reference_type, reference_id }. */
export default function ReferencePicker({ value = {}, onChange, id, disabled = false, invalid = false, describedBy, testId = "reference-picker" }) {
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState([]);
  const [active, setActive] = useState(-1);
  const text = value.reference || "";
  const linked = !!(value.reference_type && (value.reference_id || value.reference_type === "partner"));
  const timer = useRef(null);
  const seq = useRef(0);

  useEffect(() => {
    if (!open) return undefined;
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      const mine = ++seq.current;
      try {
        // The GET cache ignores params: the query goes in the URL.
        const { data } = await api.get(`/leads/reference-options?q=${encodeURIComponent(text.trim())}`, { skipCache: true });
        if (mine === seq.current) { setRows(Array.isArray(data) ? data : []); setActive(-1); }
      } catch {
        if (mine === seq.current) setRows([]);
      }
    }, 200);
    return () => clearTimeout(timer.current);
  }, [open, text]);

  const pick = (r) => {
    onChange({ reference: r.name, reference_type: r.type, reference_id: r.id || "" });
    setOpen(false);
  };
  const type = (t) => onChange({ reference: t, reference_type: "", reference_id: "" });
  const onKey = (e) => {
    if (!open && (e.key === "ArrowDown" || e.key === "ArrowUp")) { setOpen(true); return; }
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, rows.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, -1)); }
    else if (e.key === "Enter" && open && active >= 0 && rows[active]) { e.preventDefault(); pick(rows[active]); }
    else if (e.key === "Escape") setOpen(false);
  };
  const border = invalid ? "border-[var(--color-danger)]" : "border-[var(--color-border)]";

  return (
    <div className="relative">
      <input id={id} type="text" role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list"
             aria-describedby={describedBy} aria-invalid={invalid || undefined} disabled={disabled} autoComplete="off"
             value={text} data-testid={testId} placeholder="Search partner, architect, customer, staff… or type"
             onChange={(e) => { type(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
             onBlur={() => setTimeout(() => setOpen(false), 150)} onKeyDown={onKey}
             className={`w-full px-3 py-2 rounded-lg border bg-[var(--color-surface)] text-sm disabled:opacity-60 ${border} ${linked ? "pr-28" : ""}`} />
      {linked && (
        <span className="absolute right-2 top-1/2 -translate-y-1/2 text-[11px] px-2 py-0.5 rounded-full bg-[var(--color-surface-muted,#eef2f7)] text-[var(--color-text-muted)]"
              data-testid={`${testId}-linked`}>
          {KIND[value.reference_type] || "Linked"}
        </span>
      )}
      {open && rows.length > 0 && (
        <ul id={listId} role="listbox" className="absolute z-30 mt-1 w-full max-h-64 overflow-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] shadow-lg text-sm">
          {rows.map((r, i) => (
            <li key={`${r.type}:${r.id || r.name}`} role="option" aria-selected={i === active}
                onMouseDown={(e) => { e.preventDefault(); pick(r); }} data-testid={`${testId}-option`}
                className={`px-3 py-2 cursor-pointer flex items-center justify-between gap-2 ${i === active ? "bg-[var(--color-surface-muted,#eef2f7)]" : "hover:bg-[var(--color-surface-muted,#eef2f7)]"}`}>
              <span className="truncate">{r.name}</span>
              <span className="text-xs text-[var(--color-text-muted)] shrink-0">{r.detail && r.detail !== KIND[r.type] ? `${KIND[r.type]} · ${r.detail}` : KIND[r.type]}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
