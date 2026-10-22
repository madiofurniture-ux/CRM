import { useEffect, useMemo, useState } from "react";
import { ExternalLink, X } from "lucide-react";
import api from "@/lib/api";
import { istTime } from "./util";

/** A person's recorded route for a day: distance, the places they stayed, a sketch of the path, and a link that
 * opens it in Google Maps. Every opening is written to the audit log (server side). */
export default function RouteDialog({ userId, name, onClose }) {
  const [date, setDate] = useState(new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }));
  const [d, setD] = useState(null);
  useEffect(() => {
    setD(null);
    api.get("/attendance/track", { params: { user_id: userId, date }, skipCache: true }).then(({ data }) => setD(data)).catch(() => setD({ path: [], stops: [] }));
  }, [userId, date]);
  const sketch = useMemo(() => {
    const p = d?.path || [];
    if (p.length < 2) return null;
    const lats = p.map((x) => x.lat), lngs = p.map((x) => x.lng);
    const [a, b, c, e] = [Math.min(...lats), Math.max(...lats), Math.min(...lngs), Math.max(...lngs)];
    const span = Math.max(b - a, e - c) || 0.001;
    const xy = (x) => [10 + ((x.lng - c) / span) * 280, 290 - ((x.lat - a) / span) * 280];
    return { line: p.map((x) => xy(x).join(",")).join(" "), start: xy(p[0]), end: xy(p[p.length - 1]) };
  }, [d]);
  const gmaps = useMemo(() => {
    const p = d?.path || [];
    if (!p.length) return "";
    const step = Math.max(1, Math.ceil(p.length / 10));
    const pts = p.filter((_, i) => i % step === 0 || i === p.length - 1).map((x) => `${x.lat},${x.lng}`);
    return `https://www.google.com/maps/dir/${pts.join("/")}`;
  }, [d]);
  return (
    <div className="fixed inset-0 z-[60] bg-black/40 flex items-center justify-center p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="route-title" onClick={(e) => e.stopPropagation()}
           className="w-full max-w-2xl bg-[var(--color-surface)] rounded-2xl border border-[var(--color-border)] p-5 space-y-3" data-testid="route-dialog">
        <div className="flex items-center justify-between gap-2">
          <h2 id="route-title" className="font-heading font-semibold text-lg">{name}'s route</h2>
          <div className="flex items-center gap-2">
            <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="px-2 py-1 text-sm rounded border border-[var(--color-border)]" />
            <button type="button" onClick={onClose} aria-label="Close" className="p-1.5 rounded hover:bg-[var(--color-surface-muted)]"><X size={16} /></button>
          </div>
        </div>
        {!d ? <p className="text-sm text-[var(--color-text-muted)]">Loading…</p> : !d.points ? (
          <p className="text-sm text-[var(--color-text-muted)]">No route recorded on this day.</p>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              {sketch && (
                <svg viewBox="0 0 300 300" className="w-full rounded-xl bg-[var(--color-surface-muted)]" role="img" aria-label="Route sketch">
                  <polyline points={sketch.line} fill="none" stroke="var(--color-primary)" strokeWidth="2.5" strokeLinejoin="round" />
                  <circle cx={sketch.start[0]} cy={sketch.start[1]} r="5" fill="#16a34a" />
                  <circle cx={sketch.end[0]} cy={sketch.end[1]} r="5" fill="#dc2626" />
                </svg>
              )}
              {gmaps && <a href={gmaps} target="_blank" rel="noreferrer" className="text-xs mt-2 inline-flex items-center gap-1 text-[var(--color-primary)]"><ExternalLink size={12} /> Open in Google Maps</a>}
            </div>
            <div className="text-sm space-y-2">
              <div><b>{d.distance_km} km</b> · {d.points} points · {d.first}–{d.last}</div>
              <div className="font-semibold text-xs uppercase text-[var(--color-text-muted)]">Stayed at</div>
              {d.stops.length ? d.stops.map((s, i) => (
                <a key={i} href={`https://www.google.com/maps?q=${s.lat},${s.lng}`} target="_blank" rel="noreferrer"
                   className="block text-xs hover:underline">{s.from}–{s.to} ({s.minutes} min) · {s.lat.toFixed(4)}, {s.lng.toFixed(4)}</a>
              )) : <p className="text-xs text-[var(--color-text-muted)]">No stops of 10 minutes or more.</p>}
              <p className="text-[11px] text-[var(--color-text-muted)]">Last point {istTime(d.path[d.path.length - 1]?.at)}. Routes are deleted after 60 days.</p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
