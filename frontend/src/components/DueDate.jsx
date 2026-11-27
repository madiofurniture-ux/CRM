import { Calendar } from "lucide-react";
import { fmtDate, todayIST } from "@/lib/format";
import { dueState, DUE_LABEL } from "@/lib/statusColors";

/**
 * A follow-up / due date coloured by how close it is: overdue red with an
 * "Overdue" chip, today amber with a "Today" chip, the next two days blue.
 * `closed` records (won, lost, done) never show as overdue.
 */
export default function DueDate({ date, closed = false, today = todayIST(), empty = "—", icon = true, chip = true, className = "", testid }) {
  if (!date) return <span className={`text-[var(--color-text-muted)] ${className}`}>{empty}</span>;
  const st = dueState(date, today, { closed });
  return (
    <span className={`inline-flex items-center gap-1 due--${st} ${className}`} data-due={st} data-testid={testid}>
      {icon && <Calendar size={11} aria-hidden />}
      {fmtDate(date)}
      {chip && (st === "overdue" || st === "today") && <span className={`due-chip due-chip--${st}`}>{DUE_LABEL[st]}</span>}
    </span>
  );
}
