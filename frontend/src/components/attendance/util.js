// Attendance helpers shared by the attendance components (docs/ATTENDANCE.md).

// A stored UTC timestamp as India time, "HH:MM".
export function istTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Kolkata" });
}

// Muster codes → colour classes (kept readable in light and dark).
export const CODE_STYLE = {
  P: "bg-emerald-100 text-emerald-800",
  L: "bg-orange-100 text-orange-800",
  HD: "bg-amber-100 text-amber-800",
  A: "bg-red-100 text-red-800",
  LV: "bg-sky-100 text-sky-800",
  H: "bg-slate-200 text-slate-700",
  WO: "bg-slate-100 text-slate-500",
  MC: "bg-amber-100 text-amber-800",
  IN: "bg-emerald-50 text-emerald-700",
  "": "text-[var(--color-text-muted)]",
};

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export const monthNow = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }).slice(0, 7);

export const monthLabel = (m) => new Date(`${m}-01T00:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" });

export function shiftMonth(m, delta) {
  const [y, mo] = m.split("-").map(Number);
  const d = new Date(y, mo - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}
