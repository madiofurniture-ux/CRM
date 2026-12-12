import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CalendarClock } from "lucide-react";
import { RelatedCard } from "@/components/record/RecordPage";
import StaffPicker from "@/components/StaffPicker";
import api, { formatApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { VISIT_TYPES, typeLabel, visitDay, visitTime } from "@/lib/siteVisits";
import { toast } from "sonner";

/** "Site visits" on a project page: its visits and a short form to plan one (POST /site-visits). */
export default function SiteVisitsCard({ projectId, division = "", testid = "project-visits" }) {
  const [rows, setRows] = useState(null);
  const [form, setForm] = useState(null);
  const load = useCallback(() => {
    if (!projectId) return;
    api.get(`/site-visits?project_id=${encodeURIComponent(projectId)}`, { skipCache: true })
      .then(({ data }) => setRows(Array.isArray(data) ? data : [])).catch(() => setRows([]));
  }, [projectId]);
  useEffect(() => { load(); }, [load]);
  const plan = async () => {
    try {
      await api.post("/site-visits", { project_id: projectId, type: form.type, scheduled_at: form.when,
        crew: form.crewId ? [form.crewId] : [] });
      toast.success("Visit planned");
      setForm(null);
      load();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Could not plan the visit");
    }
  };
  const list = rows || [];
  const defaultType = /map/i.test(division) ? "application" : "survey";
  return (
    <RelatedCard title="Site visits" count={list.length} icon={CalendarClock} testid={testid}
      action={!form && <button className="text-xs text-[var(--color-primary)] hover:underline" data-testid={`${testid}-new`}
        onClick={() => setForm({ type: defaultType, when: "", crewId: "", crewName: "" })}>Plan a visit</button>}>
      {form && (
        <div className="space-y-2 py-2" data-testid={`${testid}-form`}>
          <select className="w-full border rounded px-2 py-1 text-sm" value={form.type} data-testid={`${testid}-type`}
            onChange={(e) => setForm({ ...form, type: e.target.value })}>
            {VISIT_TYPES.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
          <input type="datetime-local" className="w-full border rounded px-2 py-1 text-sm" value={form.when}
            data-testid={`${testid}-when`} onChange={(e) => setForm({ ...form, when: e.target.value })} />
          <StaffPicker value={form.crewName} placeholder="Crew" testId={`${testid}-crew`}
            onChange={(name, u) => setForm({ ...form, crewName: name || "", crewId: (u && u.id) || "" })} />
          <div className="flex justify-end gap-2">
            <button className="btn-ghost text-xs" onClick={() => setForm(null)}>Cancel</button>
            <button className="btn-primary text-xs" onClick={plan} disabled={!form.when} data-testid={`${testid}-save`}>Plan</button>
          </div>
        </div>
      )}
      {rows && list.length === 0 && !form && <p className="text-xs text-[var(--color-text-muted)] py-2">No visits planned.</p>}
      <ul className="divide-y divide-[var(--color-border)]">
        {list.slice(0, 10).map((v) => (
          <li key={v.id} className="py-1.5 px-1 text-sm flex justify-between gap-2" data-testid={`${testid}-row`}>
            <span className="min-w-0 truncate">{typeLabel(v.type)} · {v.status === "Done"
              ? `visited ${fmtDate(visitDay(v))}` : `${fmtDate(v.scheduled_at)} ${visitTime(v)}`}</span>
            <span className="text-xs text-[var(--color-text-muted)] shrink-0">{v.status}</span>
          </li>
        ))}
      </ul>
      <Link to="/service/visits" className="text-xs text-[var(--color-primary)] hover:underline">All visits</Link>
    </RelatedCard>
  );
}
