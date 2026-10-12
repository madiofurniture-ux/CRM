import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { X, Plus } from "lucide-react";
import api from "@/lib/api";
import ErrorState from "@/components/ErrorState";
import { errText, requestId } from "./studioUtils";

/** Choose the moodboard a product goes to, or start a new one. The create
 * carries one client_request_id for the life of the dialog, so a double
 * click (or a retry after a dropped connection) makes one board. */
export default function BoardPicker({ onPick, onClose, canCreate }) {
  const [boards, setBoards] = useState(null);
  const [err, setErr] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const rid = useRef(requestId());

  const load = () => {
    setErr(""); setBoards(null);
    api.get("/moodboards", { skipCache: true })
      .then(({ data }) => setBoards((data || []).filter((b) => b.status !== "Final")))
      .catch((e) => setErr(errText(e)));
  };
  useEffect(load, []);

  const create = async () => {
    if (busy || !name.trim()) return;
    setBusy(true);
    try {
      const { data } = await api.post("/moodboards", { name: name.trim(), client_request_id: rid.current });
      onPick(data);
    } catch (e) {
      toast.error(errText(e));
    } finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="Choose a moodboard">
      <button type="button" aria-label="Close" className="absolute inset-0 bg-black/40" onClick={onClose} />
      <div className="relative w-full max-w-md max-h-[85vh] overflow-y-auto rounded-lg bg-[var(--color-surface)] shadow-2xl p-4">
        <div className="flex items-center justify-between mb-3">
          <h2 className="font-semibold">Save to a moodboard</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="p-2 -mr-2"><X size={18} /></button>
        </div>
        {canCreate && (
          <form onSubmit={(e) => { e.preventDefault(); create(); }} className="flex gap-2 mb-4">
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} placeholder="New moodboard name"
                   aria-label="New moodboard name"
                   className="flex-1 min-h-[44px] px-3 rounded border border-[var(--color-border)] bg-[var(--color-surface)]" />
            <button type="submit" disabled={busy || !name.trim()}
                    className="inline-flex items-center gap-1 px-3 min-h-[44px] rounded bg-[var(--color-primary)] text-white text-sm font-semibold disabled:opacity-50">
              <Plus size={14} /> {busy ? "Creating…" : "Create"}
            </button>
          </form>
        )}
        {err && <ErrorState title="Couldn't load your moodboards" hint={err} onRetry={load} />}
        {!err && !boards && <div className="h-20 rounded bg-black/5 animate-pulse" aria-busy="true" />}
        {boards && boards.length === 0 && <p className="text-sm text-[var(--color-text-muted)]">No open moodboards yet. Name one above to start.</p>}
        {boards && boards.length > 0 && (
          <ul className="divide-y divide-[var(--color-border)]">
            {boards.map((b) => (
              <li key={b.id}>
                <button type="button" onClick={() => onPick(b)} className="w-full text-left py-3 min-h-[48px] hover:bg-black/5 px-1 rounded">
                  <div className="text-sm font-medium">{b.name}</div>
                  <div className="text-xs text-[var(--color-text-muted)]">
                    {b.item_count} {b.item_count === 1 ? "product" : "products"}{b.customer_name ? ` · ${b.customer_name}` : ""}
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
