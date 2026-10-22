import { useEffect, useState } from "react";
import { Crosshair, MapPin, Plus, Save, Trash2 } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { WEEKDAYS } from "./util";

const err = (e, fallback) => toast.error(formatApiError(e.response?.data?.detail) || fallback);

/** Admins: the company's attendance rules, holidays, work locations, and each person's timings, locations and
 * route tracking. docs/ATTENDANCE.md */
export default function AttendanceSettings() {
  const [s, setS] = useState(null);
  const [holidays, setHolidays] = useState([]);
  const [hol, setHol] = useState({ date: "", name: "" });
  const [sites, setSites] = useState([]);
  const [site, setSite] = useState(null);            // the location being added / edited
  const [staff, setStaff] = useState([]);
  const year = new Date().getFullYear();

  const load = () => {
    api.get("/attendance/settings", { skipCache: true }).then(({ data }) => setS(data.settings)).catch(() => {});
    api.get("/attendance/holidays", { params: { year }, skipCache: true }).then(({ data }) => setHolidays(data)).catch(() => {});
    api.get("/sites", { skipCache: true }).then(({ data }) => setSites(data || [])).catch(() => setSites([]));
    api.get("/attendance/profiles", { skipCache: true }).then(({ data }) => setStaff(data)).catch(() => setStaff([]));
  };
  useEffect(load, []); // eslint-disable-line react-hooks/exhaustive-deps -- once

  const saveRules = async () => {
    try { const { data } = await api.put("/attendance/settings", s); setS(data); toast.success("Attendance rules saved"); }
    catch (e) { err(e, "Couldn't save the rules"); }
  };
  const addHoliday = async () => {
    try { await api.post("/attendance/holidays", hol); setHol({ date: "", name: "" }); load(); }
    catch (e) { err(e, "Couldn't add the holiday"); }
  };
  const removeHoliday = async (id) => { try { await api.delete(`/attendance/holidays/${id}`); load(); } catch (e) { err(e, "Couldn't remove it"); } };
  const here = () => navigator.geolocation?.getCurrentPosition(
    (p) => setSite((x) => ({ ...x, latitude: +p.coords.latitude.toFixed(6), longitude: +p.coords.longitude.toFixed(6) })),
    () => toast.error("Couldn't get your location"), { enableHighAccuracy: true, timeout: 10000 });
  const saveSite = async () => {
    try {
      const body = { site_name: site.site_name, latitude: +site.latitude, longitude: +site.longitude, radius_meters: +site.radius_meters || 150, active: true };
      if (site.id) await api.put(`/sites/${site.id}`, body); else await api.post("/sites", body);
      setSite(null); load(); toast.success("Work location saved");
    } catch (e) { err(e, "Couldn't save the location"); }
  };
  const removeSite = async (id) => { if (!window.confirm("Remove this work location?")) return; try { await api.delete(`/sites/${id}`); load(); } catch (e) { err(e, "Couldn't remove it"); } };
  const saveStaff = async (p) => {
    try {
      await api.put(`/attendance/profiles/${p.user_id}`, { shift_start: p.shift_start, shift_end: p.shift_end, weekly_off: p.weekly_off,
        site_ids: p.site_ids, tracking: p.tracking, joined_on: p.joined_on || "" });
      toast.success(`${p.name} saved`); load();
    } catch (e) { err(e, "Couldn't save"); }
  };
  const setP = (i, patch) => setStaff((rows) => rows.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  if (!s) return <p className="text-sm text-[var(--color-text-muted)]">Loading…</p>;
  const num = (k) => ({ value: s[k], onChange: (e) => setS({ ...s, [k]: e.target.value }) });
  const box = "bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl p-5 space-y-3";
  const inp = "px-2 py-1.5 text-sm rounded-lg border border-[var(--color-border)]";
  return (
    <div className="space-y-4" data-testid="attendance-settings">
      <section className={box}>
        <h3 className="font-heading font-bold text-base">Working hours and rules</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs text-[var(--color-text-muted)]">
          <label>Shift starts<input type="time" className={`${inp} w-full mt-0.5`} {...num("shift_start")} /></label>
          <label>Shift ends<input type="time" className={`${inp} w-full mt-0.5`} {...num("shift_end")} /></label>
          <label>Grace (minutes)<input type="number" className={`${inp} w-full mt-0.5`} {...num("grace_min")} /></label>
          <label>Remind to check out after (min)<input type="number" className={`${inp} w-full mt-0.5`} {...num("checkout_reminder_min")} /></label>
          <label>Full day (minutes worked)<input type="number" className={`${inp} w-full mt-0.5`} {...num("full_day_min")} /></label>
          <label>Half day (minutes worked)<input type="number" className={`${inp} w-full mt-0.5`} {...num("half_day_min")} /></label>
          <label>Route point every (minutes)<input type="number" className={`${inp} w-full mt-0.5`} {...num("track_interval_min")} /></label>
          <label className="flex items-center gap-2 pt-5"><input type="checkbox" checked={!!s.selfie_required} onChange={(e) => setS({ ...s, selfie_required: e.target.checked })} /> Selfie required at check-in</label>
        </div>
        <div className="text-xs text-[var(--color-text-muted)]">
          Weekly off:{" "}
          {WEEKDAYS.map((w, i) => (
            <label key={w} className="inline-flex items-center gap-1 mr-3">
              <input type="checkbox" checked={s.weekly_off.includes(i)} onChange={(e) => setS({ ...s, weekly_off: e.target.checked ? [...s.weekly_off, i] : s.weekly_off.filter((d) => d !== i) })} />{w}
            </label>
          ))}
        </div>
        <div className="text-xs text-[var(--color-text-muted)] flex flex-wrap gap-3">
          Leave per year:
          {["CL", "SL", "EL"].map((k) => (
            <label key={k} className="inline-flex items-center gap-1">{k}
              <input type="number" className={`${inp} w-16`} value={s.leave_quota[k]} onChange={(e) => setS({ ...s, leave_quota: { ...s.leave_quota, [k]: e.target.value } })} />
            </label>
          ))}
        </div>
        <button type="button" onClick={saveRules} className="btn-primary text-sm" data-testid="attendance-rules-save"><Save size={14} /> Save rules</button>
      </section>

      <section className={box}>
        <h3 className="font-heading font-bold text-base">Holidays {year}</h3>
        <div className="flex flex-wrap gap-2">
          <input type="date" className={inp} value={hol.date} onChange={(e) => setHol({ ...hol, date: e.target.value })} />
          <input placeholder="Holiday name" className={`${inp} flex-1 min-w-[160px]`} value={hol.name} onChange={(e) => setHol({ ...hol, name: e.target.value })} />
          <button type="button" onClick={addHoliday} className="btn-ghost text-sm" data-testid="holiday-add"><Plus size={14} /> Add</button>
        </div>
        <div className="divide-y divide-[var(--color-border)]">
          {holidays.map((h) => (
            <div key={h.id} className="py-1.5 flex items-center gap-3 text-sm">
              <span className="w-28 text-[var(--color-text-muted)]">{fmtDate(h.date)}</span><span className="flex-1">{h.name}</span>
              <button type="button" aria-label={`Remove ${h.name}`} onClick={() => removeHoliday(h.id)} className="p-1 text-red-600"><Trash2 size={13} /></button>
            </div>
          ))}
          {!holidays.length && <p className="text-sm text-[var(--color-text-muted)]">No holidays yet.</p>}
        </div>
      </section>

      <section className={box}>
        <div className="flex items-center justify-between">
          <h3 className="font-heading font-bold text-base">Work locations</h3>
          <button type="button" className="btn-ghost text-sm" onClick={() => setSite({ site_name: "", latitude: "", longitude: "", radius_meters: 150 })} data-testid="site-add"><Plus size={14} /> Add location</button>
        </div>
        <p className="text-xs text-[var(--color-text-muted)]">Check-ins are judged against the nearest location a person is assigned to (below); someone with none is judged against the office in Business Settings.</p>
        {site && (
          <div className="grid grid-cols-2 md:grid-cols-5 gap-2 items-end p-3 rounded-xl bg-[var(--color-surface-muted)]">
            <label className="text-xs md:col-span-2">Name<input className={`${inp} w-full mt-0.5`} value={site.site_name} onChange={(e) => setSite({ ...site, site_name: e.target.value })} data-testid="site-name" /></label>
            <label className="text-xs">Latitude<input className={`${inp} w-full mt-0.5`} value={site.latitude} onChange={(e) => setSite({ ...site, latitude: e.target.value })} /></label>
            <label className="text-xs">Longitude<input className={`${inp} w-full mt-0.5`} value={site.longitude} onChange={(e) => setSite({ ...site, longitude: e.target.value })} /></label>
            <label className="text-xs">Radius (m)<input type="number" className={`${inp} w-full mt-0.5`} value={site.radius_meters} onChange={(e) => setSite({ ...site, radius_meters: e.target.value })} /></label>
            <div className="md:col-span-5 flex flex-wrap gap-2">
              <button type="button" className="btn-ghost text-xs" onClick={here}><Crosshair size={13} /> Use where I am</button>
              {site.latitude && site.longitude && <a className="text-xs self-center text-[var(--color-primary)]" target="_blank" rel="noreferrer" href={`https://www.google.com/maps?q=${site.latitude},${site.longitude}`}>Check on Google Maps</a>}
              <span className="text-[11px] self-center text-[var(--color-text-muted)]">Or copy the numbers from Google Maps (right-click the place).</span>
              <button type="button" className="btn-primary text-xs ml-auto" onClick={saveSite} data-testid="site-save">Save location</button>
              <button type="button" className="btn-ghost text-xs" onClick={() => setSite(null)}>Cancel</button>
            </div>
          </div>
        )}
        <div className="divide-y divide-[var(--color-border)]">
          {sites.map((x) => (
            <div key={x.id} className="py-1.5 flex items-center gap-3 text-sm">
              <MapPin size={14} className="text-[var(--color-text-muted)]" /><span className="flex-1">{x.site_name}</span>
              <span className="text-xs text-[var(--color-text-muted)]">{Number(x.latitude).toFixed(4)}, {Number(x.longitude).toFixed(4)} · {x.radius_meters} m</span>
              <button type="button" className="text-xs text-[var(--color-primary)]" onClick={() => setSite(x)}>Edit</button>
              <button type="button" aria-label={`Remove ${x.site_name}`} onClick={() => removeSite(x.id)} className="p-1 text-red-600"><Trash2 size={13} /></button>
            </div>
          ))}
          {!sites.length && <p className="text-sm text-[var(--color-text-muted)]">No work locations yet: everyone is checked against the office.</p>}
        </div>
      </section>

      <section className={box}>
        <h3 className="font-heading font-bold text-base">Staff</h3>
        <p className="text-xs text-[var(--color-text-muted)]">
          Blank timings use the company's. <b>Route tracking</b> records the person's location every few minutes while they are checked in and the CRM is
          open on their phone; they see a "Route recording" notice the whole time, it stops at check-out, and routes are deleted after 60 days.
          Switch it on only for field staff who have been told.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-[11px] uppercase text-[var(--color-text-muted)]"><tr>
              <th className="text-left py-2">Name</th><th className="text-left">Shift</th><th className="text-left">Weekly off</th><th className="text-left">Counted from</th><th className="text-left">Work locations</th><th className="text-left">Route</th><th /></tr></thead>
            <tbody className="divide-y divide-[var(--color-border)]">
              {staff.map((p, i) => (
                <tr key={p.user_id}>
                  <td className="py-2 pr-2 font-medium">{p.name}</td>
                  <td className="pr-2 whitespace-nowrap">
                    <input type="time" className={`${inp} w-24`} value={p.shift_start} onChange={(e) => setP(i, { shift_start: e.target.value })} aria-label={`${p.name} shift start`} />
                    <span className="mx-1">–</span>
                    <input type="time" className={`${inp} w-24`} value={p.shift_end} onChange={(e) => setP(i, { shift_end: e.target.value })} aria-label={`${p.name} shift end`} />
                  </td>
                  <td className="pr-2">
                    <select className={inp} value={p.weekly_off == null ? "" : String(p.weekly_off[0] ?? "none")}
                      onChange={(e) => setP(i, { weekly_off: e.target.value === "" ? null : e.target.value === "none" ? [] : [Number(e.target.value)] })}>
                      <option value="">Company's</option><option value="none">None</option>
                      {WEEKDAYS.map((w, d) => <option key={w} value={d}>{w}</option>)}
                    </select>
                  </td>
                  <td className="pr-2">
                    <input type="date" className={`${inp} w-36`} value={p.joined_on || p.counts_from || ""} onChange={(e) => setP(i, { joined_on: e.target.value })}
                      aria-label={`${p.name} counted from`} title="Days before this are left blank in the muster, not marked absent" />
                  </td>
                  <td className="pr-2">
                    <div className="flex flex-wrap gap-x-3">
                      {sites.map((x) => (
                        <label key={x.id} className="inline-flex items-center gap-1 text-xs">
                          <input type="checkbox" checked={p.site_ids.includes(x.id)} onChange={(e) => setP(i, { site_ids: e.target.checked ? [...p.site_ids, x.id] : p.site_ids.filter((id) => id !== x.id) })} />{x.site_name}
                        </label>
                      ))}
                      {!sites.length && <span className="text-xs text-[var(--color-text-muted)]">Office</span>}
                    </div>
                  </td>
                  <td className="pr-2"><label className="inline-flex items-center gap-1 text-xs"><input type="checkbox" checked={p.tracking} onChange={(e) => setP(i, { tracking: e.target.checked })} data-testid={`tracking-${p.user_id}`} /> Track</label></td>
                  <td><button type="button" className="btn-ghost text-xs" onClick={() => saveStaff(p)} data-testid={`staff-save-${p.user_id}`}>Save</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
