import { useState } from "react";
import { LogIn, LogOut } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { todayIST } from "@/lib/format";
import StaffPicker from "@/components/StaffPicker";

/** Mark a Helper's arrival or departure from a shared front-desk device — for staff with no CRM login
 * of their own, who otherwise have no way into attendance (and so into payroll). Logs through the same
 * POST /v1/attendance as a direct HR correction (api_hr.py: one row per employee per day, logging again
 * for the same day merges in rather than creating a second row), gated by the "hr-attendance" permission
 * (Role Manager) rather than the full Payroll grant. */
export default function KioskPanel() {
  const [person, setPerson] = useState(null);     // the chosen user object (StaffPicker)
  const [today, setToday] = useState(null);        // today's hr_attendance_logs row for them, if any
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);

  const pick = async (_name, user) => {
    setPerson(user);
    setToday(null);
    if (!user) return;
    setLoading(true);
    try {
      const date = todayIST();
      const { data } = await api.get("/v1/attendance", { params: { employee_id: user.id, from: date, to: date } });
      setToday((data || [])[0] || null);
    } catch { setToday(null); }
    finally { setLoading(false); }
  };

  const mark = async (which) => {
    if (!person || busy) return;
    setBusy(true);
    const now = new Date().toISOString();
    try {
      const { data } = await api.post("/v1/attendance", {
        employee_id: person.id, date: todayIST(),
        ...(which === "in" ? { check_in: now } : { check_out: now }),
      });
      setToday(data);
      toast.success(`${person.name}: ${which === "in" ? "arrival" : "departure"} marked`);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't mark it"); }
    finally { setBusy(false); }
  };

  const fmt = (iso) => iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";

  return (
    <div className="max-w-md mx-auto py-8 space-y-6" data-testid="kiosk-panel">
      <div>
        <label className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-2">
          Who is this?
        </label>
        <StaffPicker value={person?.name || ""} onChange={pick} placeholder="Pick a Helper…" testId="kiosk-staff-picker" />
      </div>

      {person && (
        <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5 space-y-4">
          <div className="text-center">
            <div className="text-lg font-semibold">{person.name}</div>
            {loading ? (
              <div className="text-sm text-[var(--color-text-muted)]">Checking today…</div>
            ) : (
              <div className="text-sm text-[var(--color-text-muted)]">
                {today?.check_in ? `Arrived ${fmt(today.check_in)}` : "Not arrived yet"}
                {today?.check_out ? ` · Left ${fmt(today.check_out)}` : ""}
              </div>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <button type="button" onClick={() => mark("in")} disabled={busy || loading || !!today?.check_in}
              className="flex flex-col items-center gap-2 py-6 rounded-xl bg-[var(--color-primary)] text-white font-semibold disabled:opacity-40"
              data-testid="kiosk-mark-in">
              <LogIn size={28} /> Arrived
            </button>
            <button type="button" onClick={() => mark("out")} disabled={busy || loading || !today?.check_in || !!today?.check_out}
              className="flex flex-col items-center gap-2 py-6 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] font-semibold disabled:opacity-40"
              data-testid="kiosk-mark-out">
              <LogOut size={28} /> Left
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
