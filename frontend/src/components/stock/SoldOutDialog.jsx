import { useEffect, useState } from "react";
import { X, PackageX } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

/**
 * Mark stock items sold out (docs/STOCK_SOLD_OUT.md): for pieces sold without the CRM being told.
 * Shows what will happen first (POST /inventory/sold-out/preview): which items go to 0 and Sold, and which are
 * skipped (already sold out, or held by an open sales order). On confirm the server posts one Adjustment per item
 * to the stock ledger; the toast offers Undo for the whole batch.
 */
export default function SoldOutDialog({ ids, onClose, onDone }) {
  const [plan, setPlan] = useState(null);
  const [error, setError] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let live = true;
    api.post("/inventory/sold-out/preview", { ids })
      .then(({ data }) => { if (live) { setPlan(data); setReason((data.reasons || [])[0] || ""); } })
      .catch((e) => { if (live) setError(formatApiError(e?.response?.data?.detail) || "Couldn't check these items"); });
    return () => { live = false; };
  }, [ids]);

  const undo = async (runId) => {
    try {
      const { data } = await api.post(`/inventory/sold-out/${runId}/undo`);
      const kept = data.kept?.length ? ` ${data.kept.length} changed since and were left as they are.` : "";
      toast.success(`Put back ${data.restored.length} item${data.restored.length === 1 ? "" : "s"}.${kept}`);
      onDone?.();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't undo");
    }
  };

  const confirm = async () => {
    if (saving || !plan?.mark?.length) return;
    setSaving(true);
    try {
      const { data } = await api.post("/inventory/sold-out", { ids: plan.mark.map((r) => r.id), reason, note });
      const n = data.marked.length;
      toast.success(`${n} item${n === 1 ? "" : "s"} marked sold out`,
        data.run_id ? { duration: 12000, action: { label: "Undo", onClick: () => undo(data.run_id) } } : undefined);
      onDone?.(data);
      onClose();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't mark them sold out");
    } finally { setSaving(false); }
  };

  const n = plan?.mark?.length || 0;
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="sold-out-title" data-testid="sold-out-dialog"
           className="bg-white rounded-xl border w-full max-w-lg max-h-[90vh] flex flex-col" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b">
          <h3 id="sold-out-title" className="font-heading font-semibold text-lg flex items-center gap-2">
            <PackageX size={18} /> Mark sold out
          </h3>
          <button type="button" aria-label="Close" onClick={onClose} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        <div className="p-5 overflow-y-auto space-y-4 text-sm">
          {error && <div className="text-[var(--danger)]">{error}</div>}
          {!plan && !error && <div className="text-[var(--ink-3)]">Checking the items…</div>}
          {plan && (
            <>
              <p className="text-[var(--ink-2)]">
                For pieces that were sold without the CRM being told. Each one's quantity goes to 0 in the stock ledger
                and its status becomes Sold. You can undo the whole batch right after.
              </p>
              {n > 0 && (
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">
                    Will be marked sold out ({n}{plan.units ? ` · ${plan.units} pcs` : ""})
                  </div>
                  <ul className="max-h-40 overflow-y-auto divide-y border rounded-lg" data-testid="sold-out-mark">
                    {plan.mark.map((r) => (
                      <li key={r.id} className="px-3 py-1.5 flex justify-between gap-2">
                        <span className="truncate"><span className="font-mono text-xs text-[var(--ink-3)]">{r.sku}</span> {r.name}</span>
                        <span className="font-mono shrink-0">{r.qty} → 0</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {plan.skip?.length > 0 && (
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">Left as they are ({plan.skip.length})</div>
                  <ul className="max-h-32 overflow-y-auto divide-y border rounded-lg bg-[var(--surface-2)]" data-testid="sold-out-skip">
                    {plan.skip.map((r) => (
                      <li key={r.id} className="px-3 py-1.5">
                        <div className="truncate"><span className="font-mono text-xs text-[var(--ink-3)]">{r.sku}</span> {r.name}</div>
                        <div className="text-xs text-[var(--ink-3)]">{r.why}</div>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {n > 0 && (
                <div className="grid gap-3">
                  <label className="block">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Why</span>
                    <select value={reason} onChange={(e) => setReason(e.target.value)} data-testid="sold-out-reason"
                            className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
                      {(plan.reasons || []).map((r) => <option key={r}>{r}</option>)}
                    </select>
                  </label>
                  <label className="block">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Note (optional)</span>
                    <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} data-testid="sold-out-note"
                           placeholder="e.g. sold in October, bill no. 412"
                           className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" />
                  </label>
                </div>
              )}
              {n === 0 && <div className="text-[var(--ink-2)]">Nothing to mark: every item picked is already sold out or held by an order.</div>}
            </>
          )}
        </div>
        <div className="px-5 py-4 border-t flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="btn-primary disabled:opacity-50" disabled={!n || saving} onClick={confirm}
                  data-testid="sold-out-confirm">
            {saving ? "Saving…" : `Mark ${n || ""} sold out`}
          </button>
        </div>
      </div>
    </div>
  );
}
