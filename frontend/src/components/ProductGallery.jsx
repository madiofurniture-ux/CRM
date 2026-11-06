import { useEffect, useRef, useState } from "react";
import { Search, X, Package, Check, Minus, Plus } from "lucide-react";
import api from "@/lib/api";
import { inrFull } from "@/lib/format";
import { StockBadge } from "@/components/ProductPicker";

const PAGE = 40;
const facetsCache = {}; // division ("" = every division) -> facets, so switching quotes never shows a stale set

/**
 * Pick products for a quotation by picture: a searchable grid of stock items (or Virtual Catalogue products made to
 * order) with their thumbnails. Every word typed is matched against name, SKU, model, category, colour / finish and
 * vendor code; the chips and selects narrow it. Tap cards to select them, set quantities, then "Add".
 * `onAdd([{ item, qty }])` gets GET /inventory/lookup rows (never cost unless the person may see it).
 * `division`, when given (a quotation's own), keeps the grid to that division's products — see ProductPicker.
 */
export default function ProductGallery({ onClose, onAdd, title = "Choose products", testId = "product-gallery", division = "" }) {
  const [source, setSource] = useState("stock");          // stock | virtual
  const [q, setQ] = useState("");
  const [f, setF] = useState({ category: "", vendor: "", colour: "" });
  const [inStock, setInStock] = useState(false);
  const [rows, setRows] = useState([]);
  const [more, setMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [facets, setFacets] = useState(facetsCache[division]);
  const [picked, setPicked] = useState({});              // sku -> { item, qty }
  const [adding, setAdding] = useState(false);
  const timer = useRef(null);
  const reqId = useRef(0);

  useEffect(() => {
    if (facetsCache[division]) { setFacets(facetsCache[division]); return; }
    const params = division ? `?division=${encodeURIComponent(division)}` : "";
    api.get(`/inventory/lookup/facets${params}`).then(({ data }) => { facetsCache[division] = data; setFacets(data); })
      .catch(() => setFacets({ categories: [], vendors: [], colours: [] }));
  }, [division]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [onClose]);

  const fetchPage = (offset) => {
    const id = ++reqId.current;
    const params = new URLSearchParams({ q: q.trim(), limit: String(PAGE), offset: String(offset), thumbs: "true", source });
    Object.entries(f).forEach(([k, v]) => v && params.set(k, v));
    if (inStock && source === "stock") params.set("in_stock", "true");
    if (division) params.set("division", division);
    setLoading(true);
    return api.get(`/inventory/lookup?${params.toString()}`, { skipCache: true })
      .then(({ data }) => {
        if (id !== reqId.current) return;                  // a newer search has started
        const list = Array.isArray(data) ? data : [];
        setRows((prev) => (offset ? [...prev, ...list] : list));
        setMore(list.length === PAGE);
      })
      .catch(() => { if (id === reqId.current && !offset) setRows([]); })
      .finally(() => { if (id === reqId.current) setLoading(false); });
  };

  useEffect(() => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => fetchPage(0), 250);
    return () => clearTimeout(timer.current);
  }, [q, f, inStock, source, division]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = (item) => setPicked((p) => {
    const next = { ...p };
    if (next[item.sku]) delete next[item.sku];
    else next[item.sku] = { item, qty: 1 };
    return next;
  });
  const setQty = (sku, qty) => setPicked((p) => ({ ...p, [sku]: { ...p[sku], qty: Math.max(1, qty) } }));
  const chosen = Object.values(picked);
  const add = async () => {
    if (!chosen.length || adding) return;
    setAdding(true);
    try { await onAdd(chosen); onClose(); } finally { setAdding(false); }
  };
  const sel = "min-w-0 text-sm px-2.5 py-1.5 rounded-lg border border-[var(--border,#e5e7eb)] bg-white";

  return (
    <div className="fixed inset-0 z-[70] bg-black/40 flex items-stretch sm:items-center justify-center sm:p-4" onClick={onClose}>
      <div role="dialog" aria-label={title} onClick={(e) => e.stopPropagation()} data-testid={testId}
           className="bg-white w-full sm:max-w-6xl sm:rounded-2xl shadow-2xl flex flex-col max-h-full sm:max-h-[92vh]">
        <div className="flex items-center gap-3 px-4 sm:px-5 py-3 border-b">
          <h2 className="font-semibold text-base flex-1">{title}</h2>
          <div className="flex rounded-lg bg-[var(--surface-2,#f3f4f6)] p-0.5 text-sm" role="group" aria-label="Show">
            {[["stock", "Stock items"], ["virtual", "Made to order"]].map(([k, l]) => (
              <button key={k} type="button" onClick={() => setSource(k)} aria-pressed={source === k}
                      className={`px-3 py-1 rounded-md ${source === k ? "bg-white shadow-sm font-semibold" : "text-[var(--ink-2,#4b5563)]"}`}
                      data-testid={`${testId}-source-${k}`}>{l}</button>
            ))}
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1.5 rounded-md hover:bg-black/5"><X size={18} /></button>
        </div>

        <div className="px-4 sm:px-5 py-3 border-b space-y-2">
          <div className="flex flex-wrap gap-2">
            <label className="flex items-center gap-2 flex-1 min-w-[14rem] px-3 py-2 rounded-lg border border-[var(--border,#e5e7eb)] focus-within:border-[var(--brand,#2563eb)]">
              <Search size={15} className="text-[var(--ink-3,#9ca3af)] shrink-0" />
              <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, code, colour, category or vendor code…"
                     aria-label="Search products" className="w-full outline-none text-sm bg-transparent" data-testid={`${testId}-search`} />
            </label>
            {source === "stock" && (
              <select aria-label="Vendor" value={f.vendor} onChange={(e) => setF({ ...f, vendor: e.target.value })} className={sel}>
                <option value="">All vendors</option>
                {(facets?.vendors || []).map((v) => <option key={v.code} value={v.code}>{v.name ? `${v.code} · ${v.name}` : v.code}</option>)}
              </select>
            )}
            <input aria-label="Colour or finish" list={`${testId}-colours`} value={f.colour} placeholder="Colour / finish"
                   onChange={(e) => setF({ ...f, colour: e.target.value })} className={`${sel} w-40`} />
            <datalist id={`${testId}-colours`}>{(facets?.colours || []).map((c) => <option key={c} value={c} />)}</datalist>
            {source === "stock" && (
              <label className="flex items-center gap-1.5 text-sm px-1">
                <input type="checkbox" checked={inStock} onChange={(e) => setInStock(e.target.checked)} data-testid={`${testId}-in-stock`} /> Available only
              </label>
            )}
          </div>
          {(facets?.categories || []).length > 0 && (
            <div className="flex gap-1.5 overflow-x-auto pb-1" aria-label="Categories">
              {["", ...facets.categories].map((c) => (
                <button key={c || "all"} type="button" onClick={() => setF({ ...f, category: c })} aria-pressed={f.category === c}
                        className={`shrink-0 text-xs px-3 py-1 rounded-full border ${f.category === c
                          ? "bg-[var(--brand,#2563eb)] text-white border-transparent" : "border-[var(--border,#e5e7eb)] hover:bg-black/[0.03]"}`}>
                  {c || "All"}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-4 sm:p-5">
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
            {rows.map((r) => {
              const on = Boolean(picked[r.sku]);
              return (
                <div key={r.sku} className={`relative rounded-xl border bg-white overflow-hidden transition ${on ? "ring-2 ring-[var(--brand,#2563eb)] border-transparent" : "hover:shadow-md"}`}
                     data-testid={`${testId}-card-${r.sku}`}>
                  <button type="button" onClick={() => toggle(r)} aria-pressed={on} aria-label={`${on ? "Remove" : "Choose"} ${r.name}`} className="block w-full text-left">
                    <div className="aspect-square bg-[var(--surface-2,#f3f4f6)] flex items-center justify-center">
                      {r.thumb ? <img src={r.thumb} alt="" loading="lazy" className="w-full h-full object-cover" />
                        : <Package size={28} className="text-[var(--ink-3,#9ca3af)]" aria-hidden="true" />}
                    </div>
                    <div className="p-2.5">
                      <div className="text-sm font-medium leading-snug line-clamp-2" title={r.name}>{r.name}</div>
                      <div className="text-[11px] text-[var(--ink-3,#6b7280)] truncate mt-0.5">
                        <span className="font-mono">{r.sku}</span>{r.material_finish ? ` · ${r.material_finish}` : ""}
                      </div>
                      <div className="flex items-center justify-between gap-2 mt-1.5">
                        <span className="text-sm font-semibold font-mono">{r.mrp ? inrFull(r.mrp) : "—"}</span>
                        <StockBadge item={r} />
                      </div>
                    </div>
                  </button>
                  {on && (
                    <>
                      <span className="absolute top-2 right-2 w-6 h-6 rounded-full bg-[var(--brand,#2563eb)] text-white grid place-items-center"><Check size={14} /></span>
                      <div className="flex items-center justify-between gap-1 px-2.5 pb-2.5">
                        <span className="text-xs text-[var(--ink-3,#6b7280)]">Qty</span>
                        <div className="flex items-center gap-1">
                          <button type="button" onClick={() => setQty(r.sku, picked[r.sku].qty - 1)} aria-label="One less" className="p-1 rounded border"><Minus size={12} /></button>
                          <input type="number" min="1" value={picked[r.sku].qty} onChange={(e) => setQty(r.sku, Number(e.target.value) || 1)}
                                 aria-label={`Quantity of ${r.name}`} className="w-12 text-center text-sm border rounded py-0.5" data-testid={`${testId}-qty-${r.sku}`} />
                          <button type="button" onClick={() => setQty(r.sku, picked[r.sku].qty + 1)} aria-label="One more" className="p-1 rounded border"><Plus size={12} /></button>
                        </div>
                      </div>
                    </>
                  )}
                </div>
              );
            })}
          </div>
          {!loading && rows.length === 0 && <div className="text-center text-sm text-[var(--ink-3,#6b7280)] py-12">No products match. Try fewer words or clear a filter.</div>}
          {loading && <div className="text-center text-sm text-[var(--ink-3,#6b7280)] py-4">Loading…</div>}
          {more && !loading && (
            <div className="text-center mt-4">
              <button type="button" onClick={() => fetchPage(rows.length)} className="btn-ghost" data-testid={`${testId}-more`}>Show more</button>
            </div>
          )}
        </div>

        <div className="flex items-center gap-3 px-4 sm:px-5 py-3 border-t bg-[var(--surface-2,#f9fafb)] sm:rounded-b-2xl">
          <span className="text-sm flex-1">
            {chosen.length ? `${chosen.length} product${chosen.length > 1 ? "s" : ""} chosen · ${chosen.reduce((a, c) => a + c.qty, 0)} pcs` : "Tap products to choose them"}
          </span>
          {chosen.length > 0 && <button type="button" onClick={() => setPicked({})} className="text-sm text-[var(--ink-2,#4b5563)] hover:underline">Clear</button>}
          <button type="button" onClick={add} disabled={!chosen.length || adding} className="btn-primary disabled:opacity-60" data-testid={`${testId}-add`}>
            {adding ? "Adding…" : `Add to quotation`}
          </button>
        </div>
      </div>
    </div>
  );
}
