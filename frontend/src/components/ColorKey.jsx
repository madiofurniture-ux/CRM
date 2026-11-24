import { useEffect, useRef, useState } from "react";
import { Palette } from "lucide-react";
import { TONES } from "@/lib/statusColors";

/** "Colour key" button: a small popover that explains the stage / status colours. */
export default function ColorKey({ className = "" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className={`relative inline-block ${className}`} ref={ref}>
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-surface)] text-xs text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)]"
              data-testid="color-key-button">
        <Palette size={13} aria-hidden /> Colour key
      </button>
      {open && (
        <div role="dialog" aria-label="Colour key"
             className="absolute right-0 z-40 mt-1 w-72 rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3 shadow-lg"
             data-testid="color-key">
          <ul className="space-y-2">
            {TONES.map((t) => (
              <li key={t.key} className="flex items-start gap-2">
                <span className={`tone-pill tone-pill--${t.key} shrink-0`}><span className={`tone-dot tone-dot--${t.key}`} aria-hidden />{t.label}</span>
                <span className="text-[11px] text-[var(--color-text-muted)] leading-snug pt-0.5">{t.hint}</span>
              </li>
            ))}
          </ul>
          <div className="mt-3 pt-2 border-t border-[var(--color-border)] text-[11px] text-[var(--color-text-muted)] space-y-1">
            <div><span className="due-chip due-chip--overdue">Overdue</span> follow-up or due date has passed</div>
            <div><span className="due-chip due-chip--today">Today</span> due today</div>
          </div>
        </div>
      )}
    </div>
  );
}
