import { useEffect, useState } from "react";
import { X, PackageX } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

/**
 * Mark stock items sold out (docs/STOCK_SOLD_OUT.md): for pieces sold without the CRM being told.
 * Shows what will happen first (POST /inventory/sold-out/preview): which items go to 0 and Sold, and which are
 * skipped (already sold out, or held by an open sales order). Each item's "Sold" number starts at all of it; lower it
 * when only some pieces went ("2 of 5"): only those come off and the rest stay on sale. An item held by an order can
 * have its free pieces marked. On confirm the server posts one Adjustment per item to the stock ledger; the toast
 * offers Undo for the whole batch.
 */
const fmt = (n) => Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 3 });
export default function SoldOutDialog({ ids, onClose, onDone }) {
  const [plan, setPlan] = useState(null);
  const [error, setError] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [sold, setSold] = useState({});          // id -> pieces sold, as typed

  useEffect(() => {
    let live = true;
    api.post("/inventory/sold-out/preview", { ids })
      .then(({ data }) => {
        if (!live) return;
        setPlan(data);
        setReason((data.reasons || [])[0] || "");
        setSold(Object.fromEntries([...(data.mark || []).map((r) => [r.id, r.qty]),
          ...(data.skip || []).filter((r) => r.free > 0).map((r) => [r.id, 0])]));
      })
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

  // Every item that can lose pieces: those that can go whole, and those held by an order with some free to sell.
  const rows = plan ? [...(plan.mark || []), ...(plan.skip || []).filter((r) => r.free > 0)] : [];
  const maxOf = (r) => (r.reserved > 0 ? r.free : r.qty);
  const sellOf = (r) => Math.max(0, Math.min(Number(sold[r.id]) || 0, maxOf(r)));
  const picked = rows.filter((r) => sellOf(r) > 0);
  const units = picked.reduce((a, r) => a + sellOf(r), 0);
  const skipped = (plan?.skip || []).filter((r) => !(r.free > 0));

  const confirm = async () => {
    if (saving || !picked.length) return;
    setSaving(true);
    try {
      const quantities = Object.fromEntries(picked.filter((r) => sellOf(r) < r.qty).map((r) => [r.id, sellOf(r)]));
      const { data } = await api.post("/inventory/sold-out", { ids: picked.map((r) => r.id), quantities, reason, note });
      const n = data.marked.length;
      const part = data.marked.filter((r) => r.partial).length;
      toast.success(part === n ? `${fmt(data.units)} piece${data.units === 1 ? "" : "s"} marked sold`
        : `${n} item${n === 1 ? "" : "s"} marked sold${part ? ` (${part} in part)` : " out"}`,
        data.run_id ? { duration: 12000, action: { label: "Undo", onClick: () => undo(data.run_id) } } : undefined);
      onDone?.(data);
      onClose();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't mark them sold out");
    } finally { setSaving(false); }
  };

  const n = picked.length;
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
                For pieces that were sold without the CRM being told. Say how many went: all of them takes the item to 0
                and Sold; fewer takes just those off and the rest stay on sale. You can undo the whole batch right after.
              </p>
              {rows.length > 0 && (
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">
                    How many were sold ({n} item{n === 1 ? "" : "s"}{units ? ` · ${fmt(units)} pcs` : ""})
                  </div>
                  <ul className="max-h-56 overflow-y-auto divide-y border rounded-lg" data-testid="sold-out-mark">
                    {rows.map((r) => {
                      const s = sellOf(r);
                      return (
                        <li key={r.id} className="px-3 py-1.5 flex items-center justify-between gap-2">
                          <span className="min-w-0">
                            <span className="block truncate"><span className="font-mono text-xs text-[var(--ink-3)]">{r.sku}</span> {r.name}</span>
                            {r.reserved > 0 && <span className="block text-xs text-[var(--ink-3)]">{fmt(r.reserved)} held by an order · {fmt(r.free)} free</span>}
                          </span>
                          <span className="flex items-center gap-1.5 shrink-0 font-mono">
                            <input type="number" min="0" max={maxOf(r)} step="1" inputMode="decimal" value={sold[r.id] ?? ""}
                                   aria-label={`Pieces of ${r.sku || r.name} sold`} data-testid={`sold-out-qty-${r.id}`}
                                   onChange={(e) => setSold((x) => ({ ...x, [r.id]: e.target.value }))}
                                   className="w-16 px-2 py-1 rounded border border-[var(--border)] text-right" />
                            <span className="text-xs text-[var(--ink-3)] whitespace-nowrap" data-testid={`sold-out-left-${r.id}`}>
                              of {fmt(r.qty)} → {s >= r.qty ? "0, Sold" : `${fmt(r.qty - s)} left`}
                            </span>
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}
              {skipped.length > 0 && (
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">Left as they are ({skipped.length})</div>
                  <ul className="max-h-32 overflow-y-auto divide-y border rounded-lg bg-[var(--surface-2)]" data-testid="sold-out-skip">
                    {skipped.map((r) => (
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
              {rows.length === 0 && <div className="text-[var(--ink-2)]">Nothing to mark: every item picked is already sold out or held by an order.</div>}
            </>
          )}
        </div>
        <div className="px-5 py-4 border-t flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="btn-primary disabled:opacity-50" disabled={!n || saving} onClick={confirm}
                  data-testid="sold-out-confirm">
            {saving ? "Saving…" : `Mark ${units ? `${fmt(units)} pcs` : ""} sold`}
          </button>
        </div>
      </div>
    </div>
  );
}
