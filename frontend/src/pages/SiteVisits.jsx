import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Topbar from "@/components/Topbar";
import StaffPicker from "@/components/StaffPicker";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, todayIST } from "@/lib/format";
import { byDay, typeLabel, visitDay, visitTime } from "@/lib/siteVisits";
import { toast } from "sonner";

const addDays = (iso, n) => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};

/** Site visits by crew and date (GET /site-visits): surveys, measurements, installations, Madio Architectural
 * Plasters applications, snags and service calls, with check-in / check-out (docs/DATA_MODEL_FIXES.md "Site visits"). */
export default function SiteVisits() {
  const [from, setFrom] = useState(todayIST());
  const [to, setTo] = useState(addDays(todayIST(), 6));
  const [crew, setCrew] = useState({ id: "", name: "" });
  const [rows, setRows] = useState(null);
  const load = useCallback(() => {
    const qs = new URLSearchParams({ date_from: from, date_to: to, ...(crew.id ? { crew: crew.id } : {}) });
    api.get(`/site-visits?${qs}`, { skipCache: true })
      .then(({ data }) => setRows(Array.isArray(data) ? data : [])).catch(() => setRows([]));
  }, [from, to, crew.id]);
  useEffect(() => { load(); }, [load]);
  const act = async (v, step) => {
    try {
      await api.post(`/site-visits/${v.id}/${step}`, {});
      toast.success(step === "check-in" ? "Checked in" : "Visit done");
      load();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Could not save");
    }
  };
  // A Done visit's day can be changed when it was marked done a day or more after it happened.
  const setVisitedOn = async (v, day) => {
    if (!day) return;
    try {
      await api.put(`/site-visits/${v.id}`, { visited_on: day });
      toast.success("Visit date saved");
      load();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Could not save");
    }
  };
  const days = byDay(rows || []);
  return (
    <>
      <Topbar title="Site visits" subtitle={rows ? `${rows.length} in this window` : ""} />
      <div className="p-3 sm:p-6 space-y-4" data-testid="site-visits-page">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs">From<input type="date" className="block border rounded px-2 py-1 text-sm" value={from}
            onChange={(e) => setFrom(e.target.value)} data-testid="visits-from" /></label>
          <label className="text-xs">To<input type="date" className="block border rounded px-2 py-1 text-sm" value={to}
            onChange={(e) => setTo(e.target.value)} data-testid="visits-to" /></label>
          <div className="text-xs min-w-[220px]">Crew
            <StaffPicker value={crew.name} placeholder="Everyone" testId="visits-crew"
              onChange={(name, u) => setCrew({ id: (u && u.id) || "", name: name || "" })} />
          </div>
        </div>
        {rows && days.length === 0 && <p className="text-sm text-[var(--color-text-muted)]">No visits in this window.</p>}
        {days.map(([day, visits]) => (
          <section key={day} data-testid={`visits-day-${day}`}>
            <h3 className="text-sm font-semibold mb-1">{fmtDate(day)}</h3>
            <ul className="divide-y divide-[var(--color-border)] bg-white rounded-lg border">
              {visits.map((v) => (
                <li key={v.id} className="p-3 flex flex-wrap items-center justify-between gap-2 text-sm" data-testid="visit-row">
                  <span className="min-w-0">
                    <span className="font-mono text-xs mr-2">{visitTime(v) || "—"}</span>
                    <span className="font-semibold">{typeLabel(v.type)}</span>
                    {" · "}
                    {v.project_id ? <Link to={`/projects/${v.project_id}`} className="text-[var(--color-primary)] hover:underline">{v.project_no || "Project"}</Link> : "Lead"}
                    {v.customer ? ` · ${v.customer}` : ""}
                    <span className="block text-xs text-[var(--color-text-muted)]">{v.visit_no} · {(v.crew_names || []).join(", ") || "No crew yet"}</span>
                    {v.status === "Done" && (
                      <label className="mt-1 flex items-center gap-1 text-xs text-[var(--color-text-muted)]">
                        Visited on
                        <input type="date" className="border rounded px-1.5 py-0.5 text-xs" value={visitDay(v)} max={todayIST()}
                          onChange={(e) => setVisitedOn(v, e.target.value)} aria-label="Visited on" data-testid="visit-visited-on" />
                        {visitDay(v) !== String(v.scheduled_at || "").slice(0, 10) && v.scheduled_at
                          ? <span>(planned {fmtDate(v.scheduled_at)})</span> : null}
                      </label>
                    )}
                  </span>
                  <span className="flex items-center gap-2">
                    <span className="text-xs px-2 py-0.5 rounded-full border" data-testid="visit-status">{v.status}</span>
                    {v.status === "Planned" && <button className="btn-ghost text-xs" onClick={() => act(v, "check-in")} data-testid="visit-check-in">Check in</button>}
                    {(v.status === "Planned" || v.status === "In progress") && <button className="btn-primary text-xs" onClick={() => act(v, "check-out")} data-testid="visit-check-out">Done</button>}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}
