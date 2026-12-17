import { useEffect, useState } from "react";
import api, { formatApiError } from "@/lib/api";
import { toast } from "sonner";
import { Save } from "lucide-react";

// New leads nobody has contacted (docs/LEAD_RESPONSE.md): how long a new lead may wait for a first call, message or
// visit, in working hours, and who is told when it waits twice as long. Saved on its own (PUT /lead-response/settings).
export const DAYS = [["Mon", 0], ["Tue", 1], ["Wed", 2], ["Thu", 3], ["Fri", 4], ["Sat", 5], ["Sun", 6]];

export function toggleDay(days, d) {
  return days.includes(d) ? days.filter((x) => x !== d) : [...days, d].sort((a, b) => a - b);
}

export function parseHolidays(text) {
  return String(text || "").split(/[\s,]+/).map((x) => x.trim()).filter(Boolean);
}

const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]";
const label = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";

export default function LeadResponseSettings() {
  const [s, setS] = useState(null);
  const [holidays, setHolidays] = useState("");
  const [staff, setStaff] = useState([]);
  const [saving, setSaving] = useState(false);
  const [filling, setFilling] = useState(false);

  useEffect(() => {
    api.get("/lead-response/settings").then(({ data }) => {
      setS(data);
      setHolidays((data.holidays || []).join(", "));
    }).catch(() => setS(null));
    api.get("/users/directory").then(({ data }) => setStaff((data || []).filter((u) => u.active !== false)))
      .catch(() => setStaff([]));
  }, []);

  if (!s) return null;
  const set = (k, v) => setS((x) => ({ ...x, [k]: v }));

  const save = async () => {
    if (saving) return;
    setSaving(true);
    try {
      const { data } = await api.put("/lead-response/settings", { ...s, holidays: parseHolidays(holidays) });
      setS(data);
      setHolidays((data.holidays || []).join(", "));
      toast.success("New-lead alert saved");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setSaving(false); }
  };

  const backfill = async () => {
    if (filling) return;
    setFilling(true);
    try {
      const { data } = await api.post("/lead-response/backfill");
      toast.success(`Checked ${data.checked} open leads; ${data.marked} already had a call, message or visit`);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setFilling(false); }
  };

  return (
    <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5 space-y-4" data-testid="lead-response-settings">
      <div>
        <div className="font-heading font-semibold text-sm">New leads not contacted</div>
        <p className="text-xs text-[var(--ink-3)] mt-1">
          Every new lead from the form or WhatsApp gets a time by which someone should call, message or meet the
          customer, counted in working hours. If nobody has by then, its owner gets a high-priority task on screen; if it
          still waits at the second time, the manager is told. Imported leads are left out.
        </p>
      </div>
      <label className="flex items-center gap-2 text-sm cursor-pointer">
        <input type="checkbox" checked={!!s.enabled} onChange={(e) => set("enabled", e.target.checked)}
               className="accent-[var(--brand)]" data-testid="lead-response-enabled" />
        Alert on new leads nobody has contacted
      </label>
      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className={label}>Alert the owner after (working hours)</label>
          <input type="number" min="0.25" step="0.25" value={s.hours} onChange={(e) => set("hours", e.target.value)}
                 className={input} data-testid="lead-response-hours" />
        </div>
        <div>
          <label className={label}>Tell the manager after (working hours)</label>
          <input type="number" min="0.5" step="0.25" value={s.escalate_hours}
                 onChange={(e) => set("escalate_hours", e.target.value)} className={input} data-testid="lead-response-escalate" />
        </div>
        <div>
          <label className={label}>Working hours start</label>
          <input type="time" value={s.start} onChange={(e) => set("start", e.target.value)} className={input} />
        </div>
        <div>
          <label className={label}>Working hours end</label>
          <input type="time" value={s.end} onChange={(e) => set("end", e.target.value)} className={input} />
        </div>
      </div>
      <div>
        <div className={label}>Working days</div>
        <div className="flex flex-wrap gap-2">
          {DAYS.map(([name, d]) => (
            <label key={d} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--border)] text-sm cursor-pointer">
              <input type="checkbox" checked={(s.days || []).includes(d)} onChange={() => set("days", toggleDay(s.days || [], d))}
                     className="accent-[var(--brand)]" />
              {name}
            </label>
          ))}
        </div>
      </div>
      <div>
        <label className={label}>Holidays (dates, comma separated)</label>
        <input value={holidays} onChange={(e) => setHolidays(e.target.value)} placeholder="2026-12-25, 2027-01-14"
               className={`${input} font-mono`} data-testid="lead-response-holidays" />
      </div>
      <div>
        <label className={label}>Who is told when a lead still waits</label>
        <select value={s.escalate_to || ""} onChange={(e) => set("escalate_to", e.target.value)} className={input}
                data-testid="lead-response-escalate-to">
          <option value="">The owner's manager (their Reports to)</option>
          {staff.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
        </select>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button onClick={save} disabled={saving} className="btn-primary disabled:opacity-60" data-testid="lead-response-save">
          <Save size={14} /> {saving ? "Saving…" : "Save"}
        </button>
        <button type="button" onClick={backfill} disabled={filling}
                className="text-sm text-[var(--brand)] hover:underline disabled:opacity-60" data-testid="lead-response-backfill"
                title="Open leads from before this alert: mark the ones that already show a call, WhatsApp reply, call or visit note, or a stage move">
          {filling ? "Checking…" : "Mark older leads already contacted"}
        </button>
      </div>
    </div>
  );
}
