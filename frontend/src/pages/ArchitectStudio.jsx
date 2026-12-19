import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Layers, Search, Sparkles, X } from "lucide-react";
import api from "@/lib/api";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import SendBrochureButton from "@/components/SendBrochureButton";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import ProductCard from "@/components/studio/ProductCard";
import ProductDrawer from "@/components/studio/ProductDrawer";
import AttributeFilters from "@/components/studio/AttributeFilters";
import BoardPicker from "@/components/studio/BoardPicker";
import {
  ACTIVE_BOARD_KEY, RECENT_KEY, attributeParams, errText, productQuery, pushRecent, readLocal, writeLocal,
} from "@/components/studio/studioUtils";

const PAGE = 24;

/** Architect Studio: browse the catalogue as pictures, keep selections on moodboards.
 * Filters live in the URL, so back/forward and shared links keep the context. */
export default function ArchitectStudio() {
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const q = sp.get("q") || "";
  const division = sp.get("division") || "";
  const category = sp.get("category") || "";

  const [config, setConfig] = useState(null);
  const [data, setData] = useState({ items: [], total: 0, pages: 1, facets: { divisions: {}, categories: {} } });
  const [page, setPage] = useState(1);
  const [state, setState] = useState("loading"); // loading | ok | error
  const [err, setErr] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);
  const [text, setText] = useState(q);
  const [openSku, setOpenSku] = useState("");
  const [picking, setPicking] = useState(null); // { product, variant } waiting for a board
  const [active, setActive] = useState(() => readLocal(ACTIVE_BOARD_KEY, null));
  const [saving, setSaving] = useState(false);
  const [recent, setRecent] = useState(() => readLocal(RECENT_KEY, []));
  const seq = useRef(0);

  useEffect(() => {
    api.get("/studio/config", { skipCache: true }).then(({ data: c }) => setConfig(c)).catch(() => setConfig({}));
  }, []);

  const setParam = useCallback((key, value) => {
    const next = new URLSearchParams(sp);
    if (value) next.set(key, value); else next.delete(key);
    if (key === "division") { next.delete("category"); attributeParams(next).forEach((k) => next.delete(k)); }   // another division's details do not apply
    setSp(next, { replace: true });
  }, [sp, setSp]);

  // A detail filter can hold several values ("any of"): toggling one adds or removes just that value.
  const toggleParam = useCallback((key, value) => {
    const next = new URLSearchParams(sp);
    const have = next.getAll(key);
    next.delete(key);
    (have.includes(value) ? have.filter((v) => v !== value) : [...have, value]).forEach((v) => next.append(key, v));
    setSp(next, { replace: true });
  }, [sp, setSp]);
  const clearDetails = useCallback(() => {
    const next = new URLSearchParams(sp);
    attributeParams(next).forEach((k) => next.delete(k));
    setSp(next, { replace: true });
  }, [sp, setSp]);

  // Debounce the search box into the URL.
  useEffect(() => {
    if (text === q) return undefined;
    const t = setTimeout(() => setParam("q", text.trim()), 350);
    return () => clearTimeout(t);
  }, [text, q, setParam]);
  useEffect(() => setText(q), [q]);

  const fetchPage = useCallback((pg) => {
    const my = ++seq.current; // ignore answers that arrive out of order
    // The query goes in the URL itself: lib/api's GET cache is keyed by URL and ignores `params`.
    return api.get(productQuery(sp, pg, PAGE))
      .then(({ data: d }) => (my === seq.current ? d : null));
  }, [sp]);

  const load = useCallback(() => {
    setState("loading"); setErr(""); setPage(1);
    fetchPage(1)
      .then((d) => { if (d) { setData(d); setState("ok"); } })
      .catch((e) => { setErr(errText(e, "Couldn't load the catalogue.")); setState("error"); });
  }, [fetchPage]);
  useEffect(load, [load]);

  const more = () => {
    if (loadingMore) return;
    setLoadingMore(true);
    fetchPage(page + 1)
      .then((d) => { if (d) { setData((cur) => ({ ...d, items: [...cur.items, ...d.items] })); setPage(page + 1); } })
      .catch((e) => toast.error(errText(e)))
      .finally(() => setLoadingMore(false));
  };

  const view = (p) => { setOpenSku(p.sku); pushRecent(p); setRecent(readLocal(RECENT_KEY, [])); };

  const addToBoard = async (board, product, variant = {}) => {
    if (saving) return;
    setSaving(true);
    try {
      const { data: r } = await api.post(`/moodboards/${board.id}/items`, { sku: product.sku, variant });
      const next = { id: board.id, name: board.name };
      setActive(next); writeLocal(ACTIVE_BOARD_KEY, next);
      toast.success(r.added ? `Added to “${board.name}”` : `Already on “${board.name}”`);
    } catch (e) {
      if (e?.response?.status === 404) { setActive(null); writeLocal(ACTIVE_BOARD_KEY, null); }
      toast.error(errText(e));
    } finally { setSaving(false); }
  };

  const save = (product, variant = {}) => {
    if (active) addToBoard(active, product, variant);
    else setPicking({ product, variant });
  };

  const collections = useMemo(
    () => Object.entries(data.facets?.categories || {}).sort((a, b) => b[1] - a[1]),
    [data.facets],
  );
  const divisions = Object.entries(data.facets?.divisions || {});
  const filtered = Boolean(q || division || category || attributeParams(sp).length);

  return (
    <>
      <Topbar title="Architect Studio" subtitle="Browse the catalogue and build moodboards for your projects"
              actions={<SendBrochureButton testid="studio-send-brochure" />} />
      <SectionTabs group="catalogues" />
      <div className="p-4 sm:p-6 space-y-5 pb-24" data-testid="architect-studio-page">

      <section className="rounded-lg overflow-hidden border border-[var(--color-border)] bg-gradient-to-br from-[var(--color-navy)] via-[#1f2f63] to-[var(--color-primary)] text-white p-5 md:p-7">
        <div className="text-[11px] tracking-[0.25em] uppercase opacity-70">MADIO</div>
        <h2 className="text-xl md:text-3xl font-semibold mt-1">Design with real products</h2>
        <p className="text-sm opacity-80 mt-1 max-w-xl">
          Furniture, doors &amp; windows and finishes from the MADIO catalogue. Save what fits a project to a moodboard,
          then share it as a branded PDF.
        </p>
        <form role="search" onSubmit={(e) => { e.preventDefault(); setParam("q", text.trim()); }} className="mt-4 flex flex-col sm:flex-row gap-2 max-w-2xl">
          <label className="relative flex-1">
            <span className="sr-only">Search products, finishes, codes and collections</span>
            <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-black/50" />
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search products, codes, finishes"
                   className="w-full min-h-[46px] pl-9 pr-3 rounded-md text-black bg-white" />
          </label>
          <div className="flex gap-2">
            {config?.can_save && (
              <button type="button" onClick={() => setPicking({ product: null, variant: {} })}
                      className="min-h-[46px] px-4 rounded-md bg-white text-[var(--color-navy)] text-sm font-semibold">Create moodboard</button>
            )}
            <Link to="/architect-studio/boards" className="min-h-[46px] px-4 inline-flex items-center rounded-md border border-white/40 text-sm font-semibold">
              My moodboards
            </Link>
            <Link to="/architect-studio/kits" className="min-h-[46px] px-4 inline-flex items-center rounded-md border border-white/40 text-sm font-semibold">
              Furniture kits
            </Link>
          </div>
        </form>
        {active && (
          <div className="mt-3 text-xs opacity-90">
            Saving to <Link className="underline" to={`/architect-studio/boards/${active.id}`}>{active.name}</Link>
            {" · "}
            <button type="button" className="underline" onClick={() => { setActive(null); writeLocal(ACTIVE_BOARD_KEY, null); }}>change</button>
          </div>
        )}
      </section>

      {!filtered && collections.length > 0 && (
        <section aria-label="Collections">
          <h2 className="text-sm font-semibold text-[var(--color-text)] mb-2">Collections</h2>
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
            {collections.slice(0, 8).map(([name, n]) => (
              <button key={name} type="button" onClick={() => setParam("category", name)}
                      className="text-left rounded-lg p-4 min-h-[96px] border border-[var(--color-border)] bg-[var(--color-surface)] hover:border-[var(--color-primary)] transition-colors">
                <Layers size={18} className="text-[var(--color-primary)]" />
                <div className="mt-2 text-sm font-semibold">{name}</div>
                <div className="text-xs text-[var(--color-text-muted)]">{n} {n === 1 ? "product" : "products"}</div>
              </button>
            ))}
          </div>
        </section>
      )}

      {!filtered && recent.length > 0 && (
        <section aria-label="Recently viewed">
          <h2 className="text-sm font-semibold mb-2">Recently viewed</h2>
          <div className="flex gap-2 overflow-x-auto pb-1">
            {recent.map((r) => (
              <button key={r.sku} type="button" onClick={() => setOpenSku(r.sku)}
                      className="shrink-0 text-left px-3 py-2 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] min-h-[44px]">
                <div className="text-[11px] font-mono text-[var(--color-text-muted)]">{r.sku}</div>
                <div className="text-xs font-medium max-w-[160px] truncate">{r.name}</div>
              </button>
            ))}
          </div>
        </section>
      )}

      <section aria-label="Filters" className="flex flex-wrap items-center gap-2">
        {["", ...divisions.map(([d]) => d)].map((d) => (
          <button key={d || "all"} type="button" aria-pressed={division === d} onClick={() => setParam("division", d)}
                  className={`px-3 min-h-[36px] rounded-full text-xs font-medium border ${division === d ? "bg-[var(--color-primary)] text-white border-transparent" : "border-[var(--color-border)] bg-[var(--color-surface)]"}`}>
            {d || "All"}{d && data.facets.divisions[d] ? ` (${data.facets.divisions[d]})` : ""}
          </button>
        ))}
        {data.facets?.categories && Object.keys(data.facets.categories).length > 0 && (
          <select aria-label="Category" value={category} onChange={(e) => setParam("category", e.target.value)}
                  className="min-h-[36px] px-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-xs">
            <option value="">All categories</option>
            {collections.map(([c, n]) => <option key={c} value={c}>{c} ({n})</option>)}
          </select>
        )}
        {filtered && (
          <button type="button" onClick={() => setSp({}, { replace: true })}
                  className="inline-flex items-center gap-1 text-xs underline text-[var(--color-text-muted)]"><X size={12} /> Clear filters</button>
        )}
        {state === "ok" && <span className="ml-auto text-xs text-[var(--color-text-muted)]" aria-live="polite">{data.total} {data.total === 1 ? "product" : "products"}</span>}
      </section>

      {division && state !== "error" && (
        <AttributeFilters division={division} schema={config?.attribute_schema} facets={data.facets} params={sp}
                          onToggle={toggleParam} onSet={setParam} onClear={clearDetails} />
      )}

      {state === "loading" && (
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-3" aria-busy="true">
          {Array.from({ length: 8 }, (_, i) => <div key={i} className="rounded-lg bg-black/5 animate-pulse aspect-[3/4]" />)}
        </div>
      )}
      {state === "error" && <ErrorState title="Couldn't load the catalogue" hint={err} onRetry={load} />}
      {state === "ok" && data.items.length === 0 && (
        <EmptyState icon={Sparkles} title={filtered ? "No products match these filters" : "The catalogue has no products yet"}
                    hint={filtered ? "Try a different word or clear the filters." : "Products appear here once the Virtual Catalogue has items."} />
      )}
      {state === "ok" && data.items.length > 0 && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-3">
            {data.items.map((p) => (
              <ProductCard key={p.sku} p={p} onView={view} onSave={save} saving={saving} canSave={Boolean(config?.can_edit)} />
            ))}
          </div>
          {page < data.pages && (
            <div className="text-center">
              <button type="button" onClick={more} disabled={loadingMore}
                      className="min-h-[44px] px-6 rounded-md border border-[var(--color-border)] text-sm font-medium hover:bg-black/5 disabled:opacity-50">
                {loadingMore ? "Loading…" : `Show more (${data.total - data.items.length} left)`}
              </button>
            </div>
          )}
        </>
      )}

      {openSku && (
        <ProductDrawer sku={openSku} config={config} boardName={active?.name} saving={saving}
                       onClose={() => setOpenSku("")} onSave={save} />
      )}
      {picking && (
        <BoardPicker canCreate={Boolean(config?.can_save)} onClose={() => setPicking(null)}
                     onPick={(b) => {
                       const { product, variant } = picking;
                       setPicking(null);
                       if (product) addToBoard(b, product, variant);
                       else nav(`/architect-studio/boards/${b.id}`);
                     }} />
      )}
      </div>
    </>
  );
}
