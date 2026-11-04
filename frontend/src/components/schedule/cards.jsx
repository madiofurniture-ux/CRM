import { Link } from "react-router-dom";
import { fmtDate, todayIST, isoDateIST } from "@/lib/format";
import { CheckCircle2, Circle, PackageCheck, Truck, AlertTriangle, MapPin } from "lucide-react";

/** Cards and helpers shared by the Work Scheduler and the Daily Planner (docs/WORK_SCHEDULER.md). */
export const PRIORITIES = ["Urgent", "High", "Medium", "Low"];
export const PRIORITY_TONE = {
  Urgent: "border-l-[var(--danger)]",
  High: "border-l-[#D97706]",
  Medium: "border-l-[var(--brand)]",
  Low: "border-l-[var(--border)]",
};
export const ATTENDANCE = {
  in: { label: "In", cls: "bg-emerald-50 text-emerald-700" },
  out: { label: "Left", cls: "bg-slate-100 text-slate-600" },
  leave: { label: "On leave", cls: "bg-amber-50 text-amber-700" },
};

export const shiftDate = (iso, days) => {
  const d = new Date(iso + "T00:00:00");
  d.setDate(d.getDate() + days);
  return isoDateIST(d);
};
export const dayLabel = (iso) => {
  const today = todayIST();
  if (iso === today) return "Today";
  if (iso === shiftDate(today, -1)) return "Yesterday";
  if (iso === shiftDate(today, 1)) return "Tomorrow";
  return fmtDate(iso);
};
export const hourLabel = (h) => (h === 0 ? "12 am" : h < 12 ? `${h} am` : h === 12 ? "12 pm" : `${h - 12} pm`);
export const hourOf = (t) => (t ? Number(t.slice(0, 2)) : null);
export const pad = (h) => `${String(h).padStart(2, "0")}:00`;
export const isDone = (t) => t.done || t.status === "Completed";
export const isCarried = (t) => t.status === "Rolled Over";
export const nowHourIST = () => Number(new Intl.DateTimeFormat("en-GB", { hour: "2-digit", hour12: false, timeZone: "Asia/Kolkata" }).format(new Date()));

export function TaskCard({ task, onOpen, onToggle, onDragStart, showTime = false }) {
  const done = isDone(task);
  const carried = isCarried(task);
  return (
    <div data-testid={`ws-task-${task.id}`} draggable={!carried && !!onDragStart}
      onDragStart={(e) => { e.dataTransfer.setData("text/plain", task.id); onDragStart?.(task.id); }}
      className={`flex items-start gap-1.5 rounded-md border border-[var(--border)] border-l-4 ${PRIORITY_TONE[task.priority] || PRIORITY_TONE.Medium} bg-white px-1.5 py-1 text-xs shadow-sm ${carried ? "opacity-50" : ""} ${onDragStart && !carried ? "cursor-grab" : ""}`}>
      <button type="button" disabled={carried} onClick={() => onToggle(task)} aria-label={done ? `Mark "${task.title}" not done` : `Mark "${task.title}" done`}
        className="mt-px shrink-0 text-[var(--ink-3)] hover:text-emerald-600 disabled:cursor-default">
        {done ? <CheckCircle2 size={14} className="text-emerald-600" /> : <Circle size={14} />}
      </button>
      <button type="button" onClick={() => onOpen(task)} className="text-left min-w-0 flex-1">
        <span className={`block leading-snug break-words ${done ? "line-through text-[var(--ink-3)]" : "text-[var(--ink-1,#0F172A)]"}`}>
          {showTime && task.time ? <span className="font-semibold mr-1">{task.time}{task.end_time ? `–${task.end_time}` : ""}</span> : null}{task.title}
        </span>
        {(task.location || task.linked_entity_name || carried) && (
          <span className="flex items-center gap-1 text-[10px] text-[var(--ink-3)] truncate">
            {carried ? "Carried to a later day" : (
              <>{task.location && <MapPin size={9} className="shrink-0" />}{[task.location, task.linked_entity_name].filter(Boolean).join(" · ")}</>
            )}
          </span>
        )}
      </button>
    </div>
  );
}

export function MeetCard({ meet, showTime = false }) {
  return (
    <Link to="/meets" className="block rounded-md bg-violet-50 border border-violet-200 px-1.5 py-1 text-xs text-violet-900 hover:bg-violet-100">
      <span className="font-semibold">{showTime || meet.time ? `${meet.time || ""}${meet.end_time ? `–${meet.end_time}` : ""} ` : ""}</span>
      {meet.title}
      {meet.with_person && <span className="block text-[10px] text-violet-700 truncate">with {meet.with_person}</span>}
    </Link>
  );
}


const STOCK_TONE = {
  in: "bg-teal-50 border-teal-200 text-teal-900 hover:bg-teal-100",
  out: "bg-orange-50 border-orange-200 text-orange-900 hover:bg-orange-100",
};

/** Goods coming in (goods receipt) or going out (delivery challan): opens its own screen. docs/STOCK_FLOW.md */
export function StockCard({ item, showPerson = false }) {
  const Icon = item.kind === "in" ? PackageCheck : Truck;
  return (
    <Link to={item.link} data-testid={`ws-stock-${item.id}`}
      className={`flex items-start gap-1.5 rounded-md border px-1.5 py-1 text-xs ${STOCK_TONE[item.kind]} ${item.done ? "opacity-60" : ""}`}>
      <Icon size={14} className="mt-px shrink-0" aria-hidden="true" />
      <span className="min-w-0">
        <span className={`block leading-snug break-words ${item.done ? "line-through" : ""}`}>
          {item.kind === "in" ? "Goods in" : "Delivery"}: {item.title}
        </span>
        <span className="block text-[10px] opacity-80">
          {item.status}{showPerson && item.person ? ` · ${item.person}` : ""}
          {item.late && <span className="text-[var(--danger)] font-semibold"> · late{item.was_date ? ` (was ${fmtDate(item.was_date)})` : ""}</span>}
        </span>
      </span>
      {item.late && <AlertTriangle size={12} className="ml-auto text-[var(--danger)] shrink-0" aria-label="Late" />}
    </Link>
  );
}


export function Stat({ label, value, tone = "", hint }) {
  return (
    <div className="rounded-xl border border-[var(--border)] bg-white px-3 py-2" title={hint}>
      <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">{label}</div>
      <div className={`text-lg font-heading font-semibold ${tone}`}>{value ?? 0}</div>
    </div>
  );
}

export function Attendance({ state }) {
  const a = ATTENDANCE[state];
  return a ? <span className={`text-[10px] font-semibold px-1.5 py-0.5 rounded ${a.cls}`}>{a.label}</span> : null;
}

