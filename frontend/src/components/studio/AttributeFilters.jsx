import { attributeParams, schemaKey } from "./studioUtils";

/** Filters for ONE division, built only from values that products really have (the facets the API returns).
 * Nothing is listed that no product carries, and nothing shows until a division is chosen. */
export default function AttributeFilters({ division, schema, facets, params, onToggle, onSet, onClear }) {
  const fields = (schema || {})[schemaKey(division)] || [];
  const attrs = facets?.attributes || {};
  const ranges = facets?.ranges || {};
  const groups = fields.filter((f) => attrs[f.key]);
  const sizes = fields.filter((f) => f.kind === "mm" && ranges[f.key]);
  const active = attributeParams(params).length > 0;
  if (!division) return null;
  if (!groups.length && !sizes.length) {
    return (
      <p className="text-xs text-[var(--color-text-muted)]" data-testid="no-attribute-filters">
        No product in this division has filterable details yet. Search and category still work.
      </p>
    );
  }
  return (
    <section aria-label={`${division} filters`} className="space-y-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3" data-testid="attribute-filters">
      {groups.map((f) => (
        <fieldset key={f.key}>
          <legend className="text-xs font-semibold mb-1">{f.label}</legend>
          <div className="flex flex-wrap gap-2">
            {Object.entries(attrs[f.key]).map(([value, n]) => {
              const on = params.getAll(f.key).includes(f.kind === "bool" ? (value === "Yes" ? "true" : "false") : value);
              const sent = f.kind === "bool" ? (value === "Yes" ? "true" : "false") : value;
              return (
                <button key={value} type="button" aria-pressed={on} onClick={() => (f.kind === "bool" ? onSet(f.key, on ? "" : sent) : onToggle(f.key, sent))}
                        className={`px-3 min-h-[36px] rounded-full text-xs border ${on ? "bg-[var(--color-primary)] text-white border-transparent" : "border-[var(--color-border)]"}`}>
                  {value} <span className="opacity-70">({n})</span>
                </button>
              );
            })}
          </div>
        </fieldset>
      ))}
      {sizes.length > 0 && (
        <fieldset>
          <legend className="text-xs font-semibold mb-1">Size (mm)</legend>
          <div className="flex flex-wrap gap-3">
            {sizes.map((f) => {
              const base = f.key.replace("_mm", "");
              const r = ranges[f.key];
              return (
                <div key={f.key} className="flex items-center gap-1 text-xs">
                  <span className="w-14">{base[0].toUpperCase() + base.slice(1)}</span>
                  {["min", "max"].map((end) => (
                    <input key={`${end}-${params.get(`${base}_${end}`) || ""}`} type="number" inputMode="numeric" min={0} aria-label={`${base} ${end} (mm)`} placeholder={`${end} ${end === "min" ? r.min : r.max}`}
                           defaultValue={params.get(`${base}_${end}`) || ""}
                           onBlur={(e) => onSet(`${base}_${end}`, e.target.value.trim())}
                           onKeyDown={(e) => { if (e.key === "Enter") onSet(`${base}_${end}`, e.currentTarget.value.trim()); }}
                           className="w-24 min-h-[36px] px-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)]" />
                  ))}
                </div>
              );
            })}
          </div>
        </fieldset>
      )}
      {active && <button type="button" onClick={onClear} className="text-xs underline text-[var(--color-text-muted)]">Reset detail filters</button>}
    </section>
  );
}
