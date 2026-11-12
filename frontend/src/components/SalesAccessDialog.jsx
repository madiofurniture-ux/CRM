import { useEffect, useState } from "react";
import { X, Loader2, CheckCircle2, Users } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

/**
 * Admin: open up the sales team's Roles. Shows each sales Role (Sales Executive, Associate, Manager, Salesperson, Sales
 * Manager) with exactly what would change, then applies it. Only widens: the sales team sees everyone's leads,
 * quotations, orders, visitors and customers, and gets Stock (view), Catalogues and the WhatsApp Inbox. See
 * backend/role_access.py and docs/ROLE_ACCESS.md.
 */
export default function SalesAccessDialog({ onClose, onDone }) {
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);

  useEffect(() => {
    api.get("/admin/role-access/sales", { skipCache: true }).then(({ data }) => setPlan(data))
      .catch((e) => { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read the Roles"); onClose(); });
  }, [onClose]);

  const todo = (plan?.roles || []).filter((r) => r.changes.length);
  const apply = async () => {
    if (busy || !todo.length) return;
    if (!window.confirm(`Open up ${todo.length} Role${todo.length === 1 ? "" : "s"}? People in them see everyone's sales records at once.`)) return;
    setBusy(true);
    try {
      const { data } = await api.post("/admin/role-access/sales/apply");
      setDone(data);
      toast.success("Sales Roles opened up");
      onDone?.();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save"); }
    finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-xl border w-full max-w-2xl max-h-[90vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}
        role="dialog" aria-label="Open up the sales Roles" data-testid="sales-access-dialog">
        <div className="flex items-center justify-between px-5 py-4 border-b sticky top-0 bg-white z-10">
          <h3 className="font-heading font-semibold text-lg">Open up the sales Roles</h3>
          <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        <div className="p-5 space-y-4 text-sm">
          {!plan ? <div className="text-[var(--ink-3)]">Reading the Roles…</div> : (
            <>
              <p className="text-[var(--ink-2)]">
                Sales people now see <strong>everyone's</strong> {plan.everyone_sees.join(", ").toLowerCase()} (not only records with their own
                name on them), and get {plan.added.join(", ")}. Nothing is taken away, no one gets delete or approve rights, and Tasks and
                Meet Plans stay personal. A Role limited to certain divisions keeps that limit.
              </p>
              {plan.roles.length === 0 && <p className="text-[var(--ink-3)]" data-testid="sales-access-none">No Role named Sales Executive, Associate, Manager, Salesperson or Sales Manager was found.</p>}
              {plan.roles.map((r) => (
                <div key={r.id} className="rounded-lg border p-3" data-testid={`sales-access-role-${r.name}`}>
                  <div className="flex items-center gap-2 font-semibold">
                    {r.name}
                    <span className="text-xs font-normal text-[var(--ink-3)] inline-flex items-center gap-1"><Users size={12} /> {r.people} {r.people === 1 ? "person" : "people"}</span>
                    {!r.changes.length && <span className="text-xs font-normal text-emerald-700 inline-flex items-center gap-1"><CheckCircle2 size={12} /> already open</span>}
                  </div>
                  {r.changes.length > 0 && <ul className="list-disc ml-5 mt-1 text-[var(--ink-2)]">{r.changes.map((c) => <li key={c}>{c}</li>)}</ul>}
                </div>
              ))}
              {done && (
                <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3" data-testid="sales-access-done">
                  <div className="font-semibold flex items-center gap-1.5"><CheckCircle2 size={16} className="text-emerald-600" /> Opened up: {done.changed.map((c) => c.name).join(", ") || "nothing needed changing"}</div>
                  <div className="text-xs mt-1">People see it the next time a page loads; if a screen still looks the same, ask them to refresh once.</div>
                </div>
              )}
              <div className="flex justify-end gap-2">
                <button type="button" className="btn-ghost" onClick={onClose}>Close</button>
                <button type="button" className="btn-primary disabled:opacity-60" disabled={!todo.length || busy || !!done} onClick={apply} data-testid="sales-access-apply">
                  {busy ? <Loader2 size={14} className="animate-spin" /> : null} {todo.length ? `Open up ${todo.length} Role${todo.length === 1 ? "" : "s"}` : "Nothing to change"}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
