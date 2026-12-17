import { useEffect, useRef, useState } from "react";
import { Search, Package, SlidersHorizontal, X } from "lucide-react";
import api from "@/lib/api";
import { inrFull } from "@/lib/format";

let facetsCache = null;          // the filter choices change rarely: one fetch per page load

/**
 * Search inventory and pick an item for a quotation or invoice line. Every word typed is matched on its own
 * against name, SKU, model, category, colour / finish and vendor code (vendor name too for admin/accounts), and
 * the Category, Vendor and Colour filters narrow the list. Shows live stock (available = on hand − reserved) and
 * never cost; Virtual Catalogue products (MV- codes) show as made to order.
 * `division`, when given (a quotation's own), keeps the list to that division's products — an untagged stock
 * item (no Division field on the Inventory form) still shows to every division; a Virtual Catalogue item,
 * always division-tagged at import, is held to it strictly.
 * `onPick(item)` gets the GET /inventory/lookup row.
 */
export default function ProductPicker({ onPick, placeholder = "Search product, category, colour or vendor…",
                                        testId = "product-picker", className = "", filters = true, autoFocus = false,
                                        division = "" }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [facets, setFacets] = useState(facetsCache);
  const [f, setF] = useState({ category: "", vendor: "", colour: "" });
  const timer = useRef(null);
  const box = useRef(null);
  const list = useRef(null);
  const active = Object.values(f).filter(Boolean).length;

  useEffect(() => {
    if (!open || !filters || facets) return;
    api.get("/inventory/lookup/facets").then(({ data }) => { facetsCache = data; setFacets(data); })
      .catch(() => setFacets({ categories: [], vendors: [], colours: [] }));
  }, [open, filters, facets]);

  useEffect(() => {
    if (!open) return undefined;
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      setLoading(true);
      const params = new URLSearchParams({ q: q.trim(), limit: "25" });
      Object.entries(f).forEach(([k, v]) => v && params.set(k, v));
      if (division) params.set("division", division);
      api.get(`/inventory/lookup?${params.toString()}`, { skipCache: true })
        .then(({ data }) => setRows(Array.isArray(data) ? data : []))
        .catch(() => setRows([]))
        .finally(() => setLoading(false));
    }, 250);
    return () => clearTimeout(timer.current);
  }, [q, open, f, division]);

  // In a form that scrolls (the quotation form on a phone), bring the results into view instead of leaving them
  // below the fold or under a sticky footer.
  useEffect(() => {
    if (open && rows.length) list.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [open, rows]);

  // Close when focus or a click leaves the whole picker (input, filters and list), not when moving between them.
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const pick = (item) => {
    onPick(item);
    setQ("");
    setOpen(false);
  };
  const sel = "w-full min-w-0 text-xs px-2 py-1.5 rounded-md border border-[var(--border)] bg-white";

  return (
    <div ref={box} className={`relative ${className}`} data-testid={testId}>
      <div className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-white focus-within:border-[var(--brand)]">
        <Search size={13} className="text-[var(--ink-3)] shrink-0" />
        <input
          value={q}
          onChange={(e) => { setQ(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)}
          autoFocus={autoFocus}
          enterKeyHint="search"
          onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setOpen(false); } }}
          placeholder={placeholder}
          aria-label={placeholder}
          className="w-full text-base sm:text-sm outline-none bg-transparent min-w-0"
          data-testid={`${testId}-input`}
        />
        {filters && (
          <button type="button" onClick={() => { setShowFilters((v) => !v); setOpen(true); }}
                  aria-label="Filter by category, vendor or colour" title="Filter by category, vendor or colour"
                  className={`shrink-0 flex items-center gap-1 text-[11px] font-semibold px-1.5 py-0.5 rounded ${active
                    ? "bg-[var(--brand)] text-white" : "text-[var(--ink-3)] hover:bg-[var(--surface-2)]"}`}
                  data-testid={`${testId}-filters-toggle`}>
            <SlidersHorizontal size={12} />{active ? active : ""}
          </button>
        )}
      </div>
      {open && (
        <div className="absolute z-30 mt-1 w-full min-w-[20rem] max-w-[calc(100vw-2rem)] rounded-lg border border-[var(--border)] bg-white shadow-lg">
          {filters && (showFilters || active > 0) && (
            <div className="grid grid-cols-3 gap-1.5 p-2 border-b border-[var(--border)] bg-[var(--surface-2)]" data-testid={`${testId}-filters`}>
              <select aria-label="Category" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} className={sel}>
                <option value="">All categories</option>
                {(facets?.categories || []).map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
              <select aria-label="Vendor" value={f.vendor} onChange={(e) => setF({ ...f, vendor: e.target.value })} className={sel}>
                <option value="">All vendors</option>
                {(facets?.vendors || []).map((v) => <option key={v.code} value={v.code}>{v.name ? `${v.code} · ${v.name}` : v.code}</option>)}
              </select>
              <input aria-label="Colour or finish" list={`${testId}-colours`} value={f.colour}
                     onChange={(e) => setF({ ...f, colour: e.target.value })} placeholder="Colour / finish" className={sel} />
              <datalist id={`${testId}-colours`}>
                {(facets?.colours || []).map((c) => <option key={c} value={c} />)}
              </datalist>
              {active > 0 && (
                <button type="button" onClick={() => setF({ category: "", vendor: "", colour: "" })}
                        className="col-span-3 justify-self-start flex items-center gap-1 text-[11px] text-[var(--brand)] font-semibold">
                  <X size={11} /> Clear filters
                </button>
              )}
            </div>
          )}
          <ul role="listbox" ref={list} className="max-h-72 overflow-auto">
            {loading && rows.length === 0 && <li className="px-3 py-2 text-xs text-[var(--ink-3)]">Searching…</li>}
            {!loading && rows.length === 0 && <li className="px-3 py-2 text-xs text-[var(--ink-3)]">No matching products</li>}
            {rows.map((r) => (
              <li key={r.sku} role="option" aria-selected="false">
                <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(r)}
                        className="w-full text-left px-3 py-2.5 sm:py-2 hover:bg-[var(--surface-2)] flex items-start gap-2"
                        data-testid={`${testId}-opt-${r.sku}`}>
                  <Package size={14} className="mt-0.5 text-[var(--ink-3)] shrink-0" />
                  <span className="flex-1 min-w-0">
                    <span className="block text-sm font-medium truncate" title={r.name}>{r.name}</span>
                    <span className="block text-[11px] text-[var(--ink-3)] truncate">
                      <span className="font-mono">{r.sku}</span>
                      {[r.model_no, r.category, r.material_finish, r.vendor ? `${r.vendor_code} · ${r.vendor}` : r.vendor_code]
                        .filter(Boolean).map((x) => ` · ${x}`).join("")}
                      {r.mrp ? ` · MRP ${inrFull(r.mrp)}` : ""}
                    </span>
                  </span>
                  <StockBadge item={r} />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function StockBadge({ item, qty = 0 }) {
  if (!item) return null;
  if (item.virtual) {
    // A Virtual Catalogue product: made to order by the vendor, never held in stock.
    return (
      <span title="Virtual Catalogue: made to order, not held in stock"
            className="shrink-0 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--brand)]">
        Made to order
      </span>
    );
  }
  const avail = Number(item.available ?? item.on_hand ?? 0);
  const short = qty > 0 ? avail < qty : avail <= 0;
  return (
    <span title={item.set ? `A set: ${(item.components || []).map((c) => `${c.qty} × ${c.label || c.sku}`).join(" + ")}. Counted from its pieces.`
      : `On hand ${item.on_hand ?? "?"} · reserved ${item.reserved ?? 0}`}
          className={`shrink-0 text-[10px] font-semibold px-1.5 py-0.5 rounded ${short
            ? "bg-[var(--danger-soft,#fee2e2)] text-[var(--danger,#b91c1c)]"
            : "bg-[var(--surface-2)] text-[var(--ink-2)]"}`}>
      {avail} {item.set ? `set${avail === 1 ? "" : "s"} ` : ""}avail.
    </span>
  );
}

/** A quotation line's stock (lib/useStockCheck): all from stock, or, in red, "Only 2 free · lower by 1": a stock line
 * can't ask for more than is free to sell (docs/STOCK_FLOW.md "Never more than is free"). */
export function StockSplit({ split, testId, option = false }) {
  // `option`: the line is one of a list of available options (MAP's plasters / finishes), not something held in
  // stock, so there is no stock count to warn about.
  if (option) {
    return (<span data-testid={testId} title="One of the options available; not held as stock"
      className="inline-block shrink-0 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-sky-50 text-sky-700">Available option</span>);
  }
  if (!split) return null;
  const n = (x) => Number(Number(x).toFixed(3));
  const all = split.to_order <= 0;
  return (
    <span data-testid={testId} title={`Available now: ${n(split.available)} (on hand ${n(split.on_hand)}, less what confirmed orders hold)`}
          className={`inline-block shrink-0 text-[10px] font-semibold px-1.5 py-0.5 rounded ${all
            ? "bg-emerald-50 text-emerald-700"
            : "bg-red-100 text-red-800"}`}>
      {all ? `In stock (${n(split.available)} avail.)`
        : split.from_stock > 0 ? `Only ${n(split.from_stock)} free · lower by ${n(split.to_order)}` : "Not in stock · can't be added"}
    </span>
  );
}

/** A line's rate from a stock or catalogue price. Those prices are before GST, like the rates on a quotation
 * (GST is added on the quotation's total), so the rate is the price as it stands. */
export function rateFromMrp(mrp) {
  return Math.round((Number(mrp) || 0) * 100) / 100;
}
