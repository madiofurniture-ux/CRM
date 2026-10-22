import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Download } from "lucide-react";
import { toast } from "sonner";
import api from "@/lib/api";
import { downloadFile } from "@/lib/pdf";
import { CODE_STYLE, monthLabel, monthNow, shiftMonth } from "./util";

/** Managers: the month's muster roll — every staff member, a code per day, totals and payable days; Excel download. */
export default function Muster() {
  const [month, setMonth] = useState(monthNow());
  const [d, setD] = useState(null);
  useEffect(() => {
    setD(null);
    api.get("/attendance/muster", { params: { month }, skipCache: true }).then(({ data }) => setD(data)).catch(() => toast.error("Couldn't load the muster"));
  }, [month]);
  const excel = async () => {
    try { await downloadFile(`/attendance/muster.xlsx?month=${month}`, `Attendance ${month}.xlsx`); }
    catch { toast.error("Couldn't download the Excel"); }
  };
  return (
    <section className="space-y-3" data-testid="muster">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" aria-label="Previous month" onClick={() => setMonth(shiftMonth(month, -1))} className="p-1.5 rounded hover:bg-[var(--color-surface-muted)]"><ChevronLeft size={16} /></button>
        <span className="text-sm font-semibold w-36 text-center">{monthLabel(month)}</span>
        <button type="button" aria-label="Next month" onClick={() => setMonth(shiftMonth(month, 1))} className="p-1.5 rounded hover:bg-[var(--color-surface-muted)]"><ChevronRight size={16} /></button>
        <button type="button" onClick={excel} className="ml-auto btn-ghost text-sm" data-testid="muster-excel"><Download size={14} /> Excel</button>
      </div>
      <p className="text-xs text-[var(--color-text-muted)]">
        P present · L late · HD half day · A absent (no punch, or a short day) · LV leave · H holiday · WO weekly off · MC missed check-out (half day)
      </p>
      {!d ? <p className="text-sm text-[var(--color-text-muted)]">Loading…</p> : (
        <div className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl overflow-x-auto">
          <table className="text-xs border-collapse">
            <thead className="bg-[var(--color-surface-muted)]">
              <tr>
                <th className="sticky left-0 bg-[var(--color-surface-muted)] text-left px-3 py-2 min-w-[140px]">Staff</th>
                {d.days.map((day) => <th key={day} className={`px-1 py-2 w-8 ${d.holidays[day] ? "text-slate-500" : ""}`} title={d.holidays[day] || ""}>{Number(day.slice(8))}</th>)}
                {["P", "Late", "HD", "A", "LV", "OT h", "Pay"].map((h) => <th key={h} className="px-2 py-2">{h}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--color-border)]">
              {d.rows.map((r) => (
                <tr key={r.user_id}>
                  <td className="sticky left-0 bg-[var(--color-surface)] px-3 py-1.5 font-medium whitespace-nowrap" title={`Shift ${r.shift}`}>{r.name}</td>
                  {r.days.map((c) => (
                    <td key={c.date} className="px-0.5 py-1 text-center">
                      <span className={`inline-block w-7 rounded ${CODE_STYLE[c.code] || ""}`}
                            title={[c.label, c.in && `in ${c.in}`, c.out && `out ${c.out}`, c.note].filter(Boolean).join(" · ")}>{c.code || "·"}</span>
                    </td>
                  ))}
                  <td className="px-2 text-center">{r.totals.P + r.totals.L}</td>
                  <td className="px-2 text-center">{r.totals.late}</td>
                  <td className="px-2 text-center">{r.totals.HD + r.totals.MC}</td>
                  <td className="px-2 text-center">{r.totals.A}</td>
                  <td className="px-2 text-center">{r.totals.LV}</td>
                  <td className="px-2 text-center">{Math.round(r.totals.overtime_min / 6) / 10}</td>
                  <td className="px-2 text-center font-semibold">{r.totals.payable}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
