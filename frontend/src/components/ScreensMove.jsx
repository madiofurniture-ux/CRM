import { useEffect, useState } from "react";
import { ArrowRightLeft } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

/**
 * Roles & Permissions → Move people's own screen ticks into permission sets (docs/ROLE_ACCESS.md "Screens on a
 * Role"). Shows who still has their own "Other pages" ticks and the set each would get; one button moves them all,
 * after a backup, with nobody gaining or losing a screen.
 */
export default function ScreensMove({ version = 0, onChanged }) {
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const load = () => api.get("/admin/access/screens/move", { skipCache: true }).then((r) => setPlan(r.data)).catch(() => setPlan(null));
  useEffect(() => { load(); }, [version]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!plan) return null;
  const people = (plan.people || []).filter((p) => Array.isArray(p.screens));
  const move = async () => {
    if (busy) return;
    if (!window.confirm(`Move the screen ticks of ${people.length} ${people.length === 1 ? "person" : "people"} into a permission set each?\n\nNobody gains or loses a screen. A backup is kept first, so "Put back" undoes it.`)) return;
    setBusy(true);
    try {
      const { data } = await api.post("/admin/access/screens/move");
      toast.success(`${data.moved} ${data.moved === 1 ? "person" : "people"} moved, ${data.sets} permission ${data.sets === 1 ? "set" : "sets"} made`);
      await load();
      onChanged?.();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "That didn't save"); }
    finally { setBusy(false); }
  };
  return (
    <section className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5" data-testid="screens-move">
      <h3 className="font-heading font-semibold flex items-center gap-2"><ArrowRightLeft size={16} /> People's own screen ticks</h3>
      {people.length === 0 ? (
        <p className="text-xs text-[var(--ink-3)] mt-0.5" data-testid="screens-move-done">
          {plan.moved ? `All ${plan.moved} people with a Role have their screens in permission sets: their Role and sets decide the screens below "Other pages" now.`
            : "Nobody with a Role has screen ticks of their own to move."}
        </p>
      ) : (
        <>
          <p className="text-xs text-[var(--ink-3)] mt-0.5">
            {people.length} {people.length === 1 ? "person still opens" : "people still open"} screens such as Dashboard, Items to Approve or Profit &amp; Loss
            through ticks on their own account. Moving them gives each a permission set named for them with exactly those screens, so you can
            manage screens on Roles and sets from then on. Nobody gains or loses a screen, and a backup is kept first.
          </p>
          <button type="button" className="btn-ghost text-xs mt-2" onClick={() => setOpen((o) => !o)} data-testid="screens-move-show">
            {open ? "Hide the list" : "Show who and what"}
          </button>
          {open && (
            <div className="mt-2 divide-y divide-[var(--border-light)] border border-[var(--border)] rounded-lg max-h-60 overflow-auto">
              {people.map((p) => (
                <div key={p.id} className="px-3 py-1.5 text-sm" data-testid={`screens-move-${p.username}`}>
                  <span className="font-medium">{p.name}</span>{!p.active && " (off)"}
                  <span className="text-xs text-[var(--ink-3)]"> · {p.screens.length ? `${p.set_name}, ${p.screens.length} ${p.screens.length === 1 ? "screen" : "screens"}` : "no screens of their own: no set needed"}</span>
                </div>
              ))}
            </div>
          )}
          <button type="button" className="btn-primary text-sm mt-3 disabled:opacity-50" disabled={busy} onClick={move} data-testid="screens-move-apply">
            {busy ? "Moving…" : `Move ${people.length} ${people.length === 1 ? "person" : "people"}`}
          </button>
        </>
      )}
    </section>
  );
}
