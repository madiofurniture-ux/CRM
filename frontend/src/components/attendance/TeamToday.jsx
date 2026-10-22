import { useEffect, useState } from "react";
import { Camera, MapPin, RefreshCw, Route } from "lucide-react";
import api from "@/lib/api";
import RouteDialog from "./RouteDialog";

const STATE_STYLE = {
  In: "bg-emerald-100 text-emerald-800", Out: "bg-slate-100 text-slate-700", "Missed check-out": "bg-amber-100 text-amber-800",
  "Not in yet": "bg-slate-100 text-slate-600", "Not in yet (late)": "bg-orange-100 text-orange-800", Absent: "bg-red-100 text-red-800",
  Leave: "bg-sky-100 text-sky-800", Holiday: "bg-slate-200 text-slate-700", "Weekly off": "bg-slate-100 text-slate-500",
};

/** Managers: today at a glance — who is in, late, not in yet, out, on leave or off, where they punched, with a link
 * to the route of anyone whose route is recorded. */
export default function TeamToday() {
  const [d, setD] = useState(null);
  const [route, setRoute] = useState(null);
  const load = () => api.get("/attendance/board", { skipCache: true }).then(({ data }) => setD(data)).catch(() => setD(null));
  useEffect(() => { load(); const t = setInterval(load, 120000); return () => clearInterval(t); }, []);
  if (!d) return <p className="text-sm text-[var(--color-text-muted)]">Loading…</p>;
  return (
    <section className="space-y-3" data-testid="team-today">
      <div className="flex flex-wrap items-center gap-2">
        {Object.entries(d.counts).map(([k, v]) => (
          <span key={k} className={`px-2.5 py-1 rounded-full text-xs font-semibold ${STATE_STYLE[k] || "bg-slate-100"}`}>{k}: {v}</span>
        ))}
        {d.holiday && <span className="text-xs text-[var(--color-text-muted)]">Holiday: {d.holiday}</span>}
        <button type="button" onClick={load} className="ml-auto text-xs flex items-center gap-1 text-[var(--color-text-muted)]"><RefreshCw size={13} /> Refresh</button>
      </div>
      <div className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-[11px] uppercase text-[var(--color-text-muted)] bg-[var(--color-surface-muted)]">
            <tr><th className="text-left px-4 py-2">Staff</th><th className="text-left px-4 py-2">Today</th><th className="text-left px-4 py-2">In</th>
              <th className="text-left px-4 py-2">Out</th><th className="text-left px-4 py-2">Shift</th><th className="text-left px-4 py-2">Where</th><th /></tr>
          </thead>
          <tbody className="divide-y divide-[var(--color-border)]">
            {d.rows.map((r) => (
              <tr key={r.user_id}>
                <td className="px-4 py-2 font-medium">{r.name}</td>
                <td className="px-4 py-2">
                  <span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${STATE_STYLE[r.state] || ""}`}>{r.state}</span>
                  {r.late && <span className="ml-1 text-xs text-orange-700">late</span>}
                  {r.leave && <span className="ml-1 text-xs text-[var(--color-text-muted)]">{r.leave}</span>}
                </td>
                <td className="px-4 py-2 font-mono text-xs">{r.in || "—"}{r.selfie && <Camera size={12} className="inline ml-1 text-[var(--color-text-muted)]" aria-label="selfie" />}</td>
                <td className="px-4 py-2 font-mono text-xs">{r.out || "—"}</td>
                <td className="px-4 py-2 text-xs text-[var(--color-text-muted)]">{r.shift}</td>
                <td className="px-4 py-2 text-xs">{r.site ? <><MapPin size={12} className="inline mr-1" />{r.site}</> : "—"}{r.outside && <span className="ml-1 text-amber-700">outside</span>}</td>
                <td className="px-4 py-2 text-right">
                  {r.tracking && (
                    <button type="button" className="text-xs flex items-center gap-1 text-[var(--color-primary)]" onClick={() => setRoute(r)} data-testid={`route-${r.user_id}`}>
                      <Route size={13} /> Route
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {route && <RouteDialog userId={route.user_id} name={route.name} onClose={() => setRoute(null)} />}
    </section>
  );
}
