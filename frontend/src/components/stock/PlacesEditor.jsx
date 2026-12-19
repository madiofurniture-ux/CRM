import { Plus, X } from "lucide-react";

/**
 * Where an item is when it is not all in one place: "2 on display, 2 on the floor, the rest in the godown". The
 * item's own Location holds the rest; this lists the pieces kept anywhere else. The pieces can never add up to more
 * than the quantity in stock (the server checks too). docs/STOCK_PLACES.md
 */
export const placesTotal = (places) => (places || []).reduce((n, p) => n + (Number(p.qty) || 0), 0);

/** The item's places with the rest at its main location, as lifecycle.stock_places does. */
export function stockPlaces(item) {
  const pieces = (item?.places || []).filter((p) => Number(p.qty) > 0);
  const rest = (Number(item?.qty) || 0) - placesTotal(pieces);
  const main = rest > 0 || !pieces.length ? [{ location: item?.location || "", qty: Math.max(rest, 0) || (Number(item?.qty) || 0) }] : [];
  return [...main, ...pieces.map((p) => ({ location: p.location, qty: Number(p.qty) }))];
}

export default function PlacesEditor({ location, qty, places, options, onChange }) {
  const list = places || [];
  const total = placesTotal(list);
  const stock = Number(qty) || 0;
  const over = total > stock;
  const open = list.length > 0;
  const set = (i, patch) => onChange(list.map((p, j) => (j === i ? { ...p, ...patch } : p)));
  const names = [...new Set([...(options || []), ...list.map((p) => p.location).filter(Boolean)])];
  return (
    <div className="sm:col-span-2 rounded-lg border border-[var(--border)] p-3" data-testid="places-editor">
      <div className="flex items-center justify-between gap-2">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">Not all in one place?</div>
          <div className="text-xs text-[var(--ink-3)]">
            Say how many are elsewhere, such as 2 on display and 2 on the floor. The rest stay at {location || "the Location above"}.
          </div>
        </div>
        <button type="button" className="btn-ghost text-xs shrink-0" disabled={stock < 2 && !open}
                onClick={() => onChange([...list, { location: "", qty: 1 }])} data-testid="places-add">
          <Plus size={13} /> Add a place
        </button>
      </div>
      {open && (
        <div className="mt-3 space-y-2">
          {list.map((p, i) => (
            <div key={i} className="flex items-center gap-2" data-testid={`place-row-${i}`}>
              <input type="number" min="1" step="1" value={p.qty} aria-label={`Quantity in place ${i + 1}`}
                     onChange={(e) => set(i, { qty: e.target.value === "" ? "" : Number(e.target.value) })}
                     className="w-20 px-2 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid={`place-qty-${i}`} />
              <span className="text-xs text-[var(--ink-3)]">at</span>
              <select value={p.location} aria-label={`Place ${i + 1}`} onChange={(e) => set(i, { location: e.target.value })}
                      className="flex-1 min-w-0 px-2 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid={`place-loc-${i}`}>
                <option value="">Choose a place…</option>
                {names.map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
              <button type="button" aria-label={`Remove place ${i + 1}`} onClick={() => onChange(list.filter((_, j) => j !== i))}
                      className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={14} /></button>
            </div>
          ))}
          <div className={`text-xs ${over ? "text-[var(--danger,#b42318)] font-semibold" : "text-[var(--ink-3)]"}`} data-testid="places-summary">
            {over
              ? `These add up to ${total}, but only ${stock} are in stock.`
              : `${Math.max(stock - total, 0)} at ${location || "the main location"}, ${total} elsewhere, ${stock} in all.`}
          </div>
        </div>
      )}
    </div>
  );
}
