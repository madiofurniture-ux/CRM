import { BookmarkPlus, Eye } from "lucide-react";
import ProductImage from "./ProductImage";
import { money } from "./studioUtils";

export default function ProductCard({ p, onView, onSave, saving, canSave }) {
  return (
    <article className="group rounded-[var(--radius-md,10px)] border border-[var(--color-border)] bg-[var(--color-surface)] overflow-hidden flex flex-col"
             data-testid={`studio-card-${p.sku}`}>
      <button type="button" onClick={() => onView(p)} className="text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-primary)]"
              aria-label={`View details of ${p.name}`}>
        <ProductImage src={p.thumb} alt={p.name} className="transition-transform duration-300 group-hover:scale-[1.02]" />
      </button>
      <div className="p-3 flex flex-col gap-1 flex-1">
        <div className="text-[11px] font-mono text-[var(--color-text-muted)]">{p.sku}</div>
        <h3 className="text-sm font-semibold text-[var(--color-text)] leading-snug line-clamp-2">{p.name}</h3>
        <div className="text-xs text-[var(--color-text-muted)]">
          {[p.division, p.category].filter(Boolean).join(" · ")}
        </div>
        {p.dimensions && <div className="text-xs text-[var(--color-text-muted)]">{p.dimensions}</div>}
        {p.price != null && (
          <div className="text-sm font-medium text-[var(--color-text)]">
            {money(p.price)}{p.unit ? <span className="text-xs font-normal text-[var(--color-text-muted)]"> / {p.unit}</span> : null}
            <span className="text-[11px] font-normal text-[var(--color-text-muted)]"> indicative</span>
          </div>
        )}
        {p.needs_estimate && (
          <div className="text-[11px] text-[var(--color-text-muted)]">Indicative; confirmed by the estimator</div>
        )}
        <div className="mt-auto pt-2 flex gap-2">
          <button type="button" onClick={() => onView(p)}
                  className="flex-1 inline-flex items-center justify-center gap-1 min-h-[40px] rounded-[var(--radius-sm)] border border-[var(--color-border)] text-xs font-medium hover:bg-[var(--color-surface-2,#f4f4f2)]">
            <Eye size={14} /> Details
          </button>
          {canSave && (
            <button type="button" onClick={() => onSave(p)} disabled={saving}
                    className="flex-1 inline-flex items-center justify-center gap-1 min-h-[40px] rounded-[var(--radius-sm)] bg-[var(--color-primary)] text-white text-xs font-semibold hover:bg-[var(--color-primary-hover)] disabled:opacity-50">
              <BookmarkPlus size={14} /> Save
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
