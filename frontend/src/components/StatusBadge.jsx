const TONES = {
  neutral: "bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]",
  success: "bg-[var(--moss-soft,#e7f6ee)] text-[var(--color-success)]",
  warning: "bg-[var(--warn-soft,#fdf3e1)] text-[var(--color-warning)]",
  danger: "bg-[var(--danger-soft,#fdecea)] text-[var(--color-danger)]",
  primary: "bg-[var(--color-primary-soft)] text-[var(--color-primary-hover)]",
};
const DOTS = { neutral: "bg-[var(--color-text-muted)]", success: "bg-[var(--color-success)]", warning: "bg-[var(--color-warning)]",
  danger: "bg-[var(--color-danger)]", primary: "bg-[var(--color-primary)]" };

/** Small pill for a status, stage or count. `tone` picks a token-driven pairing whose text is at least 4.5:1 on its background;
 * the optional dot repeats the tone so colour is never the only signal next to the text. */
export default function StatusBadge({ children, tone = "neutral", dot = false }) {
  const t = TONES[tone] ? tone : "neutral";
  return (
    <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-semibold ${TONES[t]}`}>
      {dot && <span className={`w-1.5 h-1.5 rounded-full ${DOTS[t]}`} aria-hidden="true" />}
      {children}
    </span>
  );
}
