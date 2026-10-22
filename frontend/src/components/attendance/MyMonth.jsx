import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import api from "@/lib/api";
import { CODE_STYLE, WEEKDAYS, monthLabel, monthNow, shiftMonth } from "./util";

/** This person's month: one tile per day (Present / Late / Half day / Absent / Leave / Holiday / Weekly off),
 * the month's totals and leave balances. */
export default function MyMonth({ refreshKey }) {
  const [month, setMonth] = useState(monthNow());
  const [d, setD] = useState(null);
  useEffect(() => {
    api.get("/attendance/me", { params: { month }, skipCache: true }).then(({ data }) => setD(data)).catch(() => setD(null));
  }, [month, refreshKey]);
  if (!d) return null;
  const first = new Date(`${d.days[0].date}T00:00:00`);
  const pad = (first.getDay() + 6) % 7;                           // Monday first
  const t = d.totals;
  return (
    <div className="grid gap-4 lg:grid-cols-3" data-testid="my-month">
      <section className="lg:col-span-2 bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl p-5">
        <header className="flex items-center justify-between mb-3">
          <div>
            <h3 className="font-heading font-bold text-base">My month</h3>
            <p className="text-xs text-[var(--color-text-muted)]">Shift {d.shift}</p>
          </div>
          <div className="flex items-center gap-1">
            <button type="button" aria-label="Previous month" onClick={() => setMonth(shiftMonth(month, -1))} className="p-1.5 rounded hover:bg-[var(--color-surface-muted)]"><ChevronLeft size={16} /></button>
            <span className="text-sm font-semibold w-36 text-center">{monthLabel(month)}</span>
            <button type="button" aria-label="Next month" onClick={() => setMonth(shiftMonth(month, 1))} className="p-1.5 rounded hover:bg-[var(--color-surface-muted)]"><ChevronRight size={16} /></button>
          </div>
        </header>
        <div className="grid grid-cols-7 gap-1 text-center text-[11px]">
          {WEEKDAYS.map((w) => <div key={w} className="text-[var(--color-text-muted)] font-semibold py-1">{w}</div>)}
          {Array.from({ length: pad }).map((_, i) => <div key={`p${i}`} />)}
          {d.days.map((c) => (
            <div key={c.date} title={[c.label, c.in && `in ${c.in}`, c.out && `out ${c.out}`, c.note].filter(Boolean).join(" · ")}
                 className={`rounded-lg py-1.5 ${CODE_STYLE[c.code] || ""}`}>
              <div className="font-semibold">{Number(c.date.slice(8))}</div>
              <div className="text-[10px]">{c.code === "L" ? "Late" : c.code || "·"}</div>
            </div>
          ))}
        </div>
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs mt-3 text-[var(--color-text-muted)]">
          <span>Present <b className="text-[var(--color-text)]">{t.P + t.L}</b></span>
          <span>Late <b className="text-[var(--color-text)]">{t.late}</b></span>
          <span>Half days <b className="text-[var(--color-text)]">{t.HD + t.MC}</b></span>
          <span>Absent <b className="text-[var(--color-text)]">{t.A}</b></span>
          <span>Leave <b className="text-[var(--color-text)]">{t.LV}</b></span>
          <span>Overtime <b className="text-[var(--color-text)]">{Math.round(t.overtime_min / 6) / 10} h</b></span>
          <span>Payable days <b className="text-[var(--color-text)]">{t.payable}</b></span>
        </div>
      </section>
      <section className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl p-5">
        <h3 className="font-heading font-bold text-base mb-3">Leave this year</h3>
        <div className="space-y-2">
          {d.leave.map((b) => (
            <div key={b.category} className="flex items-center justify-between text-sm">
              <span>{b.label}</span>
              <span className="text-xs text-[var(--color-text-muted)]">
                {b.quota == null ? `${b.used} taken` : <><b className="text-[var(--color-text)]">{b.left}</b> of {b.quota} left</>}
                {b.pending ? ` · ${b.pending} pending` : ""}
              </span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
