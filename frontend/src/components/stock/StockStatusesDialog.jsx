import { useEffect, useState } from "react";
import { Loader2, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

/**
 * Inventory → Fix statuses (administrators): every status word stored on stock items that isn't on the one list
 * (In Stock, Display, Sold, Missing, Reserved), blank included, with how many items carry it and the status it most
 * likely means. Pick a status per word and apply: only the status changes, and the change can be undone.
 * docs/INVENTORY_REVAMP_PLAN.md step 3
 */
export default function StockStatusesDialog({ onClose, onDone }) {
  const [data, setData] = useState(null);
  const [picks, setPicks] = useState({});          // stored word -> { on, to }
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);

  const load = async () => {
    try {
      const { data: d } = await api.get("/inventory/statuses/review", { skipCache: true });
      setData(d);
      setPicks(Object.fromEntries(d.rows.map((r) => [r.status, { on: !!r.suggested, to: r.suggested || "" }])));
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't open the status review");
      onClose();
    }
  };
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps -- once

  const set = (word, patch) => setPicks((p) => ({ ...p, [word]: { ...p[word], ...patch } }));
  const chosen = data ? data.rows.filter((r) => picks[r.status]?.on && picks[r.status]?.to) : [];
  const items = chosen.reduce((n, r) => n + r.items, 0);
  const label = (word) => (word === "" ? "No status" : word);

  const apply = async () => {
    if (!chosen.length || busy) return;
    setBusy(true);
    try {
      const { data: res } = await api.post("/inventory/statuses/apply",
        { changes: chosen.map((r) => ({ from_status: r.status, to_status: picks[r.status].to })) }, { timeout: 120000 });
      setDone(res);
      onDone?.();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save the statuses");
    } finally { setBusy(false); }
  };

  const undo = async () => {
    if (!done?.run_id || busy) return;
    setBusy(true);
    try {
      const { data: res } = await api.post(`/inventory/statuses/undo/${done.run_id}`, {});
      toast.success(`${res.restored} item${res.restored === 1 ? "" : "s"} put back${res.kept ? `, ${res.kept} changed since and kept` : ""}`);
      setDone(null);
      onDone?.();
      await load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't undo the change");
    } finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-[60] bg-black/40 flex items-center justify-center p-4" onClick={busy ? undefined : onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="stock-statuses-title" onClick={(e) => e.stopPropagation()}
           className="w-full max-w-2xl max-h-[92vh] flex flex-col bg-[var(--surface)] rounded-xl border border-[var(--border)]" data-testid="stock-statuses">
        <div className="flex items-center justify-between px-5 pt-5">
          <h2 id="stock-statuses-title" className="font-heading text-lg font-semibold">Fix stock statuses</h2>
          <button type="button" onClick={onClose} disabled={busy} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        {!data ? (
          <div className="p-10 flex justify-center"><Loader2 className="animate-spin" /></div>
        ) : done ? (
          <div className="px-5 py-8 text-sm space-y-3" data-testid="stock-statuses-done">
            <div className="text-base font-semibold">Done</div>
            <p>{done.changed} item{done.changed === 1 ? "" : "s"} now carry a status from the list.</p>
            {done.run_id && (
              <button type="button" onClick={undo} disabled={busy} className="btn-ghost text-sm" data-testid="stock-statuses-undo">Undo this change</button>
            )}
          </div>
        ) : (
          <>
            <p className="px-5 text-xs text-[var(--ink-3)] mt-1">
              Stock uses one list of statuses: {data.statuses.join(", ")}. {data.off_list} item{data.off_list === 1 ? "" : "s"} carry
              an older or blank status. Pick the status each word means. Only the status changes, and you can undo it.
            </p>
            {data.rows.length === 0 ? (
              <div className="p-10 text-center text-sm text-[var(--ink-3)]" data-testid="stock-statuses-none">Every item has a status from the list.</div>
            ) : (
              <div className="px-5 mt-3 overflow-auto">
                <table className="w-full text-sm" data-no-stack>
                  <thead><tr className="text-left text-xs text-[var(--ink-3)]">
                    <th className="py-1.5 w-8"></th><th>Stored today</th><th>Items</th><th>Change to</th>
                  </tr></thead>
                  <tbody>
                    {data.rows.map((r) => (
                      <tr key={r.status || "(blank)"} className="border-t border-[var(--border)]" data-testid={`stock-statuses-row-${r.status || "blank"}`}>
                        <td className="py-2">
                          <input type="checkbox" checked={!!picks[r.status]?.on} disabled={!picks[r.status]?.to}
                            onChange={(e) => set(r.status, { on: e.target.checked })} aria-label={`Change ${label(r.status)}`} />
                        </td>
                        <td>
                          <div className="font-medium">{label(r.status)}</div>
                          <div className="text-xs text-[var(--ink-3)]">{r.sample.map((s) => s.sku || s.name).filter(Boolean).join(", ")}{r.items > r.sample.length ? " …" : ""}</div>
                        </td>
                        <td>{r.items}</td>
                        <td>
                          <select value={picks[r.status]?.to || ""} data-testid={`stock-statuses-pick-${r.status || "blank"}`}
                            onChange={(e) => set(r.status, { to: e.target.value, on: !!e.target.value })}
                            className="border border-[var(--border)] rounded-md px-2 py-1 bg-white">
                            <option value="">Pick a status</option>
                            {data.statuses.map((s) => <option key={s} value={s}>{s}</option>)}
                          </select>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="px-5 py-4 mt-2 border-t border-[var(--border)] flex justify-end gap-2">
              <button type="button" onClick={onClose} disabled={busy} className="btn-ghost text-sm">Close</button>
              {data.rows.length > 0 && (
                <button type="button" onClick={apply} disabled={!chosen.length || busy} className="btn-primary text-sm disabled:opacity-50" data-testid="stock-statuses-apply">
                  {busy ? "Saving…" : `Change ${items} item${items === 1 ? "" : "s"}`}
                </button>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
