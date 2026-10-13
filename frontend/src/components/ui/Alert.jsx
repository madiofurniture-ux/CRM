import { AlertTriangle, CheckCircle2, Info, XCircle, X } from "lucide-react";

const TONES = {
  info: { box: "bg-[var(--color-primary-soft)] border-[var(--color-primary)]/30 text-[var(--color-text)]", icon: Info, colour: "text-[var(--color-primary)]" },
  success: { box: "bg-[var(--moss-soft,#e7f6ee)] border-[var(--color-success)]/30 text-[var(--color-text)]", icon: CheckCircle2, colour: "text-[var(--color-success)]" },
  warning: { box: "bg-[var(--warn-soft,#fdf3e1)] border-[var(--color-warning)]/30 text-[var(--color-text)]", icon: AlertTriangle, colour: "text-[var(--color-warning)]" },
  danger: { box: "bg-[var(--danger-soft,#fdecea)] border-[var(--color-danger)]/30 text-[var(--color-text)]", icon: XCircle, colour: "text-[var(--color-danger)]" },
};

/** An inline message. Warnings and errors are announced at once (role="alert"); the rest politely (role="status"). */
export default function Alert({ tone = "info", title, children, onDismiss, className = "" }) {
  const t = TONES[tone] || TONES.info;
  const Icon = t.icon;
  return (
    <div role={tone === "danger" || tone === "warning" ? "alert" : "status"} className={`flex gap-3 rounded-[var(--radius-md)] border p-3 text-sm ${t.box} ${className}`}>
      <Icon size={18} className={`shrink-0 mt-0.5 ${t.colour}`} aria-hidden="true" />
      <div className="flex-1 min-w-0">
        {title && <div className="font-semibold">{title}</div>}
        {children && <div className={title ? "mt-0.5 text-[var(--color-text-muted)]" : ""}>{children}</div>}
      </div>
      {onDismiss && <button type="button" onClick={onDismiss} aria-label="Dismiss" className="shrink-0 -mr-1 p-1 rounded hover:bg-black/5"><X size={16} /></button>}
    </div>
  );
}
