import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { MessageCircle, Phone, Settings2 } from "lucide-react";
import { toast } from "sonner";
import api from "@/lib/api";
import { inr } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { waHref } from "@/components/products/productText";
import SectionCard from "@/components/SectionCard";
import EmptyState from "@/components/EmptyState";

const TONE = { before: "bg-sky-50 text-sky-700", due: "bg-amber-50 text-amber-700", overdue: "bg-orange-50 text-orange-700",
  late: "bg-red-50 text-red-700" };

/**
 * Payment reminders (docs/PAYMENT_REMINDERS.md): who to remind about money owed today, with the message written for
 * the stage it is at. "WhatsApp" opens the person's own WhatsApp with the message ready and records the reminder, so
 * the rhythm moves on; "Called" records a phone call instead. Hidden for a Role without company-wide receipts.
 */
export default function PaymentReminders() {
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [all, setAll] = useState(false);
  const [setup, setSetup] = useState(false);
  const load = useCallback(() => api.get("/payment-reminders", { skipCache: true })
    .then(({ data: d }) => setData(d)).catch(() => setData(null)), []);
  useEffect(() => { load(); }, [load]);
  if (!data) return null;

  const record = async (r, channel) => {
    try {
      await api.post("/payment-reminders/sent", { kind: r.kind, id: r.id, channel });
      toast.success(channel === "call" ? `Call to ${r.customer} recorded` : `Reminder to ${r.customer} recorded`);
      load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Couldn't record the reminder"); }
  };
  const rows = all ? data.rows : data.rows.filter((r) => r.due_now);
  return (
    <SectionCard title={`Payment reminders${data.due_now ? ` · ${data.due_now} to send today` : ""}`}
      subtitle={data.due_now ? `${inr(data.due_now_amount)} to remind about. Sent from your WhatsApp; the next one comes round on its own.`
        : "Nobody needs a reminder today."}
      action={(
        <span className="flex items-center gap-3">
          <button type="button" onClick={() => setAll((v) => !v)} className="text-xs text-[var(--color-primary)] hover:underline"
                  data-testid="reminders-toggle">{all ? "Only today's" : `All upcoming (${data.rows.length})`}</button>
          {user?.role === "admin" && (
            <button type="button" onClick={() => setSetup((v) => !v)} aria-label="Reminder settings" className="text-[var(--color-text-muted)]">
              <Settings2 size={15} /></button>
          )}
        </span>
      )}>
      {setup && <ReminderSettings settings={data.settings} connected={data.whatsapp_connected} onSaved={load} />}
      {!rows.length ? <EmptyState title={all ? "Nothing is owed near its due date." : "No reminders due today."} /> : (
        <ul className="divide-y divide-[var(--color-border)]" data-testid="payment-reminders">
          {rows.map((r) => (
            <li key={`${r.kind}-${r.id}`} className="py-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5" data-testid={`reminder-${r.id}`}>
              <Link to={r.kind === "project" ? `/projects/${r.id}` : r.customer_id ? `/customers/${r.customer_id}` : "/outstanding"}
                    className="min-w-0 flex-1 group">
                <div className="text-sm font-medium text-[var(--color-text)] truncate group-hover:underline">{r.customer || "—"}</div>
                <div className="text-xs text-[var(--color-text-muted)] flex flex-wrap items-center gap-1.5">
                  <span className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${TONE[r.stage] || ""}`}>{r.stage_label}</span>
                  <span>{r.kind === "project" ? "Project" : "Invoice"} {r.ref} · {r.why}</span>
                  {r.sent_count > 0 && <span>· reminded {r.sent_count}×</span>}
                </div>
              </Link>
              <span className="text-sm font-semibold font-mono tabular-nums">{inr(r.amount)}</span>
              {r.due_now && (
                <span className="flex items-center gap-1.5">
                  {r.phone ? (
                    <a href={waHref(r.phone, r.message)} target="_blank" rel="noreferrer" onClick={() => record(r, "whatsapp-click")}
                       className="px-2.5 py-1.5 rounded-lg bg-[#25D366] text-white text-xs font-semibold flex items-center gap-1"
                       data-testid={`reminder-wa-${r.id}`}><MessageCircle size={13} /> WhatsApp</a>
                  ) : <span className="text-xs text-[var(--color-text-muted)]">No phone</span>}
                  <button type="button" onClick={() => record(r, "call")} title="I called them instead"
                          className="px-2 py-1.5 rounded-lg border border-[var(--color-border)] text-xs flex items-center gap-1"
                          data-testid={`reminder-call-${r.id}`}><Phone size={12} /> Called</button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}

function ReminderSettings({ settings, connected, onSaved }) {
  const [f, setF] = useState(settings);
  const save = async () => {
    try { await api.put("/payment-reminders/settings", f); toast.success("Reminder settings saved"); onSaved(); }
    catch (e) { toast.error(e?.response?.data?.detail?.toString?.() || "Couldn't save"); }
  };
  const n = (k, label, min, max) => (
    <label className="text-xs text-[var(--color-text-muted)] flex flex-col gap-1">{label}
      <input type="number" min={min} max={max} value={f[k]} onChange={(e) => setF({ ...f, [k]: Number(e.target.value) })}
             className="px-2 py-1.5 rounded border border-[var(--color-border)] text-sm text-[var(--color-text)] w-24" />
    </label>
  );
  return (
    <div className="mb-3 p-3 rounded-lg bg-[var(--color-surface-muted)] space-y-3" data-testid="reminder-settings">
      <div className="flex flex-wrap gap-4">
        {n("before_days", "Days before due", 0, 30)}
        {n("every_days", "Then every (days)", 1, 60)}
        {n("max_reminders", "At most", 1, 20)}
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" checked={!!f.auto} onChange={(e) => setF({ ...f, auto: e.target.checked })} className="mt-1" />
        <span>Send them automatically on WhatsApp each morning
          <span className="block text-xs text-[var(--color-text-muted)]">
            {connected ? "WhatsApp Business is connected. Customers who haven't messaged you in 24 hours need an approved template, which isn't set up yet."
              : "WhatsApp Business isn't connected yet, so nothing goes out on its own: use the WhatsApp buttons."}
          </span></span>
      </label>
      <button type="button" onClick={save} className="btn-primary text-xs" data-testid="reminder-settings-save">Save</button>
    </div>
  );
}
