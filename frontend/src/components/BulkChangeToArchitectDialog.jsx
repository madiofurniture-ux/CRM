import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import Dialog from "@/components/ui/Dialog";
import PicklistSelect from "@/components/PicklistSelect";
import api from "@/lib/api";

const STATUS_STYLE = {
  changed: "bg-emerald-50 text-emerald-700", skipped: "bg-slate-100 text-slate-700", failed: "bg-red-50 text-red-700",
};
const STATUS_LABEL = { changed: "Changed", skipped: "Skipped", failed: "Failed" };

/** Mass "Change to architect" from a list view (Salesforce: tick rows → action → confirm → per-row results;
 *  docs/CONTACTS.md "Customer → architect"). `people` = [{id, name}] ticked; `kind` "customer" (Customers list) or
 *  "contact" (Contacts list). Each person goes through the same single change as the customer page: the customer
 *  record and every lead, quotation and sale on it stay linked; each keeps their own company as the firm.
 *  POST /contacts-bulk/change-to-architect. */
export default function BulkChangeToArchitectDialog({ people, kind = "customer", onClose, onDone }) {
  const [form, setForm] = useState({ type: "Architect", note: "" });
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const input = "w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";
  const names = people.map((p) => p.name).filter(Boolean);

  const run = async () => {
    setBusy(true);
    try {
      const ids = people.map((p) => p.id);
      const { data } = await api.post("/contacts-bulk/change-to-architect", {
        ...form, [kind === "contact" ? "contact_ids" : "customer_ids"]: ids,
      });
      setResult(data);
      if (data.changed) toast.success(`${data.changed} changed to architect${data.changed === 1 ? "" : "s"}`);
      onDone?.(data);
    } catch (e) {
      const d = e?.response?.data?.detail;
      toast.error(typeof d === "string" ? d : d?.message || "Couldn't change these customers");
    } finally {
      setBusy(false);
    }
  };

  const footer = result ? (
    <button type="button" className="px-3 py-2 rounded-lg bg-[var(--color-primary)] text-white text-sm" onClick={onClose} data-testid="bcta-close">Done</button>
  ) : (
    <>
      <button type="button" className="px-3 py-2 rounded-lg border border-[var(--color-border)] text-sm" onClick={onClose}>Cancel</button>
      <button type="button" className="px-3 py-2 rounded-lg bg-[var(--color-primary)] text-white text-sm disabled:opacity-60"
              disabled={busy || !people.length} onClick={run} data-testid="bcta-save">
        {busy ? "Changing…" : `Change ${people.length} to architect${people.length === 1 ? "" : "s"}`}
      </button>
    </>
  );

  return (
    <Dialog title={result ? "Change to architect: results" : `Change ${people.length} to architect${people.length === 1 ? "" : "s"}`}
            onClose={onClose} footer={footer}>
      {!result ? (
        <div className="space-y-3 text-sm" data-testid="bulk-change-to-architect">
          <p className="text-[var(--color-text-muted)]">
            {people.length === 1 ? "This customer becomes an architect" : `These ${people.length} customers become architects`}, each
            with the same contact card. Their leads, quotations, orders and payments stay linked as they are, and the change is
            written on their timelines. Each keeps their own company as the firm.
          </p>
          <div className="max-h-28 overflow-y-auto rounded-lg bg-[var(--color-surface-muted)] px-3 py-2 text-xs" data-testid="bcta-names">
            {names.slice(0, 50).join(", ")}{names.length > 50 ? ` and ${names.length - 50} more` : ""}
          </div>
          <label className="block">
            <span className="text-xs text-[var(--color-text-muted)]">Type (for all of them)</span>
            <PicklistSelect list="architect_types" value={form.type} onChange={(v) => setForm((f) => ({ ...f, type: v?.target ? v.target.value : v }))}
                            required className={input} testId="bcta-type" />
          </label>
          <label className="block">
            <span className="text-xs text-[var(--color-text-muted)]">Why (optional, shown on each timeline)</span>
            <input className={input} value={form.note} onChange={(e) => setForm((f) => ({ ...f, note: e.target.value }))}
                   placeholder="Were saved as customers by mistake" data-testid="bcta-note" />
          </label>
        </div>
      ) : (
        <div className="space-y-3 text-sm" data-testid="bcta-results">
          <div className="flex flex-wrap gap-2">
            {["changed", "skipped", "failed"].map((k) => (
              <span key={k} className={`px-2 py-1 rounded text-xs font-semibold ${STATUS_STYLE[k]}`} data-testid={`bcta-count-${k}`}>
                {STATUS_LABEL[k]} {result[k] || 0}
              </span>
            ))}
          </div>
          <ul className="max-h-72 overflow-y-auto divide-y divide-[var(--color-border)]">
            {result.results.map((r) => (
              <li key={`${r.kind}-${r.id}`} className="py-1.5 flex items-center gap-2" data-testid="bcta-row">
                <span className={`shrink-0 text-[10px] font-semibold px-1.5 py-0.5 rounded ${STATUS_STYLE[r.status]}`}>{STATUS_LABEL[r.status]}</span>
                <span className="flex-1 min-w-0 truncate">
                  {r.architect_id && result.can_open_architect
                    ? <Link to={`/architects/${r.architect_id}`} className="text-[var(--color-primary)] hover:underline">{r.name || r.id}</Link>
                    : (r.name || r.id)}
                </span>
                <span className="text-xs text-[var(--color-text-muted)] text-right">{r.message}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Dialog>
  );
}
