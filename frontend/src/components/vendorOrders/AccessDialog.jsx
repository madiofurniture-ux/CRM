import { useEffect, useState } from "react";
import { X, Loader2, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

/** Admin: turn Vendor Orders on for the Roles that keep and read the tracking sheet (Accounts and D&W keep it, the
 * managers read it). Shows what would change first; only widens. GET / POST /admin/role-access/vendor-orders. */
export default function AccessDialog({ onClose }) {
  const { refreshRoles } = useAuth();
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);

  useEffect(() => {
    api.get("/admin/role-access/vendor-orders", { skipCache: true }).then(({ data }) => setPlan(data))
      .catch((e) => toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read the Roles"));
  }, []);

  const apply = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/admin/role-access/vendor-orders/apply");
      setDone(data);
      refreshRoles?.();
      toast.success(data.changed.length ? `Vendor Orders turned on for ${data.changed.length} Role(s)` : "Nothing to change");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't change the Roles"); }
    finally { setBusy(false); }
  };

  const todo = (plan?.roles || []).filter((r) => !r.done);
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Who sees Vendor Orders" data-testid="vo-access-dialog"
        className="bg-white rounded-2xl border w-full max-w-lg max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b">
          <h3 className="font-heading font-semibold text-lg inline-flex items-center gap-2"><ShieldCheck size={18} /> Who sees Vendor Orders</h3>
          <button onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <div className="p-5 space-y-3 text-sm">
          <p>Anyone whose Role opens Stock already sees vendor orders. This also gives them to:</p>
          <ul className="list-disc ml-5 space-y-0.5">
            <li><strong>{(plan?.keepers || ["Accounts"]).join(", ")}</strong> and Roles limited to <strong>{plan?.division || "D&W"}</strong>: view, add and edit orders, record payments</li>
            <li><strong>{(plan?.readers || ["Managers"]).join(", ")}</strong>: view</li>
          </ul>
          <p className="text-[var(--ink-3)]">Everyone's orders, never delete. You can fine-tune any Role later in Roles &amp; permissions (row "Vendor Orders").</p>
          {!plan && <Loader2 size={16} className="animate-spin" />}
          {plan && (plan.roles.length === 0
            ? <p className="text-amber-800">None of the company's Roles has one of these names or is limited to {plan.division}. Give Vendor Orders to a Role in Roles &amp; permissions.</p>
            : (
              <table className="w-full text-sm border rounded-lg" data-testid="vo-access-roles">
                <thead className="text-xs text-[var(--ink-3)] bg-[var(--surface-2,#f7f7f7)]"><tr><th className="text-left px-3 py-1.5">Role</th><th className="text-right px-3 py-1.5">People</th><th className="text-left px-3 py-1.5">Change</th></tr></thead>
                <tbody>
                  {plan.roles.map((r) => (
                    <tr key={r.id} className="border-t"><td className="px-3 py-1.5">{r.name}</td><td className="px-3 py-1.5 text-right">{r.people}</td>
                      <td className="px-3 py-1.5">{r.done ? <span className="text-[var(--ink-3)]">Already on</span> : r.changes.join("; ")}</td></tr>
                  ))}
                </tbody>
              </table>
            ))}
          {done && <p className="text-emerald-700" data-testid="vo-access-done">{done.changed.length ? `Turned on for ${done.changed.map((c) => c.name).join(", ")}.` : "Every listed Role already had it."} People see it the next time they open the app.</p>}
        </div>
        <div className="px-5 py-4 border-t flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Close</button>
          <button className="btn-primary disabled:opacity-60" onClick={apply} disabled={busy || !todo.length || !!done} data-testid="vo-access-apply">
            {busy ? "Saving…" : todo.length ? `Turn on for ${todo.length} Role${todo.length === 1 ? "" : "s"}` : "All set"}
          </button>
        </div>
      </div>
    </div>
  );
}
