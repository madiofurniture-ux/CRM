import { forwardRef } from "react";
import { Loader2 } from "lucide-react";

const VARIANTS = {
  primary: "bg-[var(--color-primary)] text-white border-transparent hover:bg-[var(--color-primary-hover)] shadow-[var(--shadow-card)]",
  secondary: "bg-[var(--color-surface)] text-[var(--color-text)] border-[var(--color-border-strong,var(--color-border))] hover:bg-[var(--color-surface-muted)]",
  ghost: "bg-transparent text-[var(--color-text-muted)] border-transparent hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)]",
  danger: "bg-[var(--color-danger)] text-white border-transparent hover:opacity-90",
  "danger-outline": "bg-[var(--color-surface)] text-[var(--color-danger)] border-[var(--color-border-strong,var(--color-border))] hover:bg-[var(--danger-soft,#fdecea)]",
};
const SIZES = { sm: "min-h-[32px] px-3 text-xs", md: "min-h-[40px] px-4 text-sm", lg: "min-h-[44px] px-5 text-sm" };

/** The one button. `loading` disables it and shows a spinner (so a double click cannot submit twice); the label stays readable
 * to screen readers. Defaults to type="button" so it never submits a form by accident. */
const Button = forwardRef(function Button({ variant = "primary", size = "md", loading = false, icon: Icon, children, className = "", disabled, type = "button", ...rest }, ref) {
  return (
    <button ref={ref} type={type} disabled={disabled || loading} aria-busy={loading || undefined}
            className={`inline-flex items-center justify-center gap-2 rounded-[var(--radius-md)] border font-semibold transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${VARIANTS[variant] || VARIANTS.primary} ${SIZES[size] || SIZES.md} ${className}`}
            {...rest}>
      {loading ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : Icon ? <Icon size={15} aria-hidden="true" /> : null}
      {children}
    </button>
  );
});
export default Button;

/** A button with only an icon. `label` is required: it is the accessible name and the tooltip. */
export const IconButton = forwardRef(function IconButton({ label, icon: Icon, size = 40, className = "", ...rest }, ref) {
  return (
    <button ref={ref} type="button" aria-label={label} title={label} style={{ width: size, height: size }}
            className={`inline-flex items-center justify-center rounded-[var(--radius-md)] text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)] disabled:opacity-50 ${className}`} {...rest}>
      <Icon size={18} aria-hidden="true" />
    </button>
  );
});
