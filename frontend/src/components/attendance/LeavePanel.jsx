import { useEffect, useMemo, useState } from "react";
import { Check, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { fmtDate, todayIST } from "@/lib/format";

const CATS = [["CL", "Casual leave"], ["SL", "Sick leave"], ["EL", "Earned leave"], ["LOP", "Loss of pay (unpaid)"]];
const STATUS = { Pending: "bg-amber-100 text-amber-800", Approved: "bg-emerald-100 text-emerald-800", Rejected: "bg-red-100 text-red-800" };

/** Apply for leave (CL / SL / EL / LOP) and see your requests; managers approve or reject everyone's. Approved
 * leave shows as LV in the muster and counts as paid (LOP unpaid) for payroll. */
export default function LeavePanel({ manager, onChange }) {
  const { user } = useAuth();
  const [form, setForm] = useState({ category: "CL", date_from: todayIST(), date_to: todayIST(), reason: "" });
  const [rows, setRows] = useState([]);
  const [names, setNames] = useState({});
  const [busy, setBusy] = useState(false);
  const load = () => api.get("/v1/leave", { skipCache: true }).then(({ data }) => setRows(data || [])).catch(() => setRows([]));
  useEffect(() => {
    load();
    api.get("/users/directory").then(({ data }) => setNames(Object.fromEntries((data || []).map((u) => [u.id, u.name])))).catch(() => {});
  }, []);
  const apply = async () => {
    if (form.date_to < form.date_from) { toast.error("The leave must end on or after its first day"); return; }
    setBusy(true);
    try {
      await api.post("/v1/leave", { ...form, employee_id: user.id });
      toast.success("Leave requested");
      setForm({ ...form, reason: "" });
      load(); onChange?.();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't request the leave"); }
    finally { setBusy(false); }
  };
  const decide = async (id, status) => {
    try { await api.post(`/v1/leave/${id}/status`, { status }); toast.success(`Leave ${status.toLowerCase()}`); load(); onChange?.(); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't update the leave"); }
  };
  const pending = useMemo(() => rows.filter((r) => r.status === "Pending" && r.employee_id !== user?.id), [rows, user]);
  const label = (c, t) => (CATS.find(([k]) => k === c) || [null, t === "Unpaid" ? "Loss of pay" : "Leave"])[1];
  return (
    <div className="grid gap-4 lg:grid-cols-3" data-testid="leave-panel">
      <section className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl p-5 space-y-3">
        <h3 className="font-heading font-bold text-base">Apply for leave</h3>
        <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} className="w-full px-3 py-2 text-sm rounded-xl border border-[var(--color-border)]" data-testid="leave-category">
          {CATS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <div className="grid grid-cols-2 gap-2">
          <label className="text-xs text-[var(--color-text-muted)]">From<input type="date" value={form.date_from} onChange={(e) => setForm({ ...form, date_from: e.target.value, date_to: e.target.value > form.date_to ? e.target.value : form.date_to })} className="mt-0.5 w-full px-2 py-1.5 text-sm rounded-lg border border-[var(--color-border)]" /></label>
          <label className="text-xs text-[var(--color-text-muted)]">To<input type="date" value={form.date_to} onChange={(e) => setForm({ ...form, date_to: e.target.value })} className="mt-0.5 w-full px-2 py-1.5 text-sm rounded-lg border border-[var(--color-border)]" /></label>
        </div>
        <input placeholder="Reason" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} className="w-full px-3 py-2 text-sm rounded-xl border border-[var(--color-border)]" />
        <button type="button" onClick={apply} disabled={busy} className="btn-primary text-sm w-full disabled:opacity-60" data-testid="leave-apply">{busy ? "Sending…" : "Request leave"}</button>
      </section>
      <section className="lg:col-span-2 bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl p-5 space-y-3">
        {manager && (
          <>
            <h3 className="font-heading font-bold text-base">Waiting for approval ({pending.length})</h3>
            {pending.length ? pending.map((r) => (
              <div key={r.id} className="flex flex-wrap items-center gap-2 text-sm border-b border-[var(--color-border)] pb-2">
                <b>{names[r.employee_id] || r.employee_name || "Staff"}</b>
                <span>{label(r.category, r.leave_type)}</span>
                <span className="text-xs text-[var(--color-text-muted)]">{fmtDate(r.date_from)}{r.date_to !== r.date_from ? ` – ${fmtDate(r.date_to)}` : ""}</span>
                <span className="text-xs text-[var(--color-text-muted)] flex-1 truncate">{r.reason}</span>
                <button type="button" onClick={() => decide(r.id, "Approved")} className="text-xs px-2 py-1 rounded bg-emerald-100 text-emerald-800 flex items-center gap-1" data-testid={`leave-approve-${r.id}`}><Check size={12} /> Approve</button>
                <button type="button" onClick={() => decide(r.id, "Rejected")} className="text-xs px-2 py-1 rounded bg-red-100 text-red-800 flex items-center gap-1"><X size={12} /> Reject</button>
              </div>
            )) : <p className="text-sm text-[var(--color-text-muted)]">Nothing waiting.</p>}
          </>
        )}
        <h3 className="font-heading font-bold text-base pt-2">{manager ? "All leave" : "My leave"}</h3>
        <div className="max-h-80 overflow-y-auto divide-y divide-[var(--color-border)]">
          {rows.length ? rows.map((r) => (
            <div key={r.id} className="py-2 flex flex-wrap items-center gap-2 text-sm">
              {manager && <b className="w-32 truncate">{names[r.employee_id] || r.employee_name || "Staff"}</b>}
              <span>{label(r.category, r.leave_type)}</span>
              <span className="text-xs text-[var(--color-text-muted)]">{fmtDate(r.date_from)}{r.date_to !== r.date_from ? ` – ${fmtDate(r.date_to)}` : ""}</span>
              <span className={`ml-auto px-2 py-0.5 rounded-full text-xs font-semibold ${STATUS[r.status] || ""}`}>{r.status}</span>
            </div>
          )) : <p className="text-sm text-[var(--color-text-muted)]">No leave yet.</p>}
        </div>
      </section>
    </div>
  );
}
