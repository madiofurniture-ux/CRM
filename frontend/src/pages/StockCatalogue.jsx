import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { BookOpen, Boxes, CheckCircle2, Download, Layers, Loader2, Presentation, Share2, Truck } from "lucide-react";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import Modal from "@/components/products/ProductModal";
import ShareDialog, { downloadPptx, openCatalogueFile } from "@/components/CatalogueShare";
import { useTenantConfig } from "@/context/TenantConfigContext";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";

const field = "px-3 py-2 rounded-lg bg-[var(--color-surface)] border border-[var(--color-border)] text-sm";
const KINDS = [["", "Both"], ["stock", "In stock"], ["incoming", "Arriving"]];

/** What the catalogue page prints over the picture (mirrors stock_catalogue.badge, without the quantities). */
export function availability(r) {
  const when = r.expected_date ? `by ${fmtDate(r.expected_date)}` : "";
  if (r.in_stock > 0) {
    return { tone: "stock", text: `${r.in_stock} in stock`, detail: r.incoming > 0 ? `${r.incoming} more arriving ${when}`.trim() : "" };
  }
  return { tone: "incoming", text: `${r.incoming} arriving`, detail: when || "date not given" };
}

function Pill({ r }) {
  const a = availability(r);
  const t = a.tone === "stock" ? "won" : "hold";
  return (
    <span className="inline-flex flex-col leading-tight">
      <span className={`tone-pill tone-pill--${t} self-start`} data-tone={t}>
        {a.tone === "stock" ? <CheckCircle2 size={12} /> : <Truck size={12} />} {a.text}
      </span>
      {a.detail && <span className="text-xs text-[var(--color-text-muted)] mt-0.5">{a.detail}</span>}
    </span>
  );
}

/** Stock & incoming catalogue (docs/STOCK_CATALOGUE.md): pick furniture that is ready in the store and furniture
 * still on its way on purchase orders, and make one MADIO catalogue of it, saved on the Catalogues page to share. */
export default function StockCatalogue() {
  const { divisions } = useTenantConfig();
  const navigate = useNavigate();
  const [division, setDivision] = useState("Furniture");
  const [category, setCategory] = useState("");
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState(() => new Set());
  const [making, setMaking] = useState(false);
  const [made, setMade] = useState(null);
  const month = new Date().toLocaleDateString("en-IN", { month: "long", year: "numeric", timeZone: "Asia/Kolkata" });
  const [form, setForm] = useState({ title: `Ready stock & arriving soon — ${month}`, subtitle: "", show_prices: true,
                                     show_quantities: false, audience: "external", intro: null });
  const set = (p) => setForm((f) => ({ ...f, ...p }));

  const filters = useMemo(() => ({ division: division === "All" ? "" : division, category,
                                   kinds: kind ? [kind] : ["stock", "incoming"], q: q.trim() }), [division, category, kind, q]);
  const load = useCallback(() => {
    const qs = new URLSearchParams({ division: filters.division, category: filters.category, kinds: filters.kinds.join(","), q: filters.q });
    api.get(`/stock-catalogue/items?${qs}`, { skipCache: true })
      .then(({ data: d }) => {
        setData(d);
        // The "About us" page starts from the company's own introduction; once staff edit it, it stays as they wrote it.
        setForm((f) => (f.intro === null && typeof d.intro === "string" ? { ...f, intro: d.intro } : f));
        // Everything is ticked when it fits in one catalogue; a longer list starts empty, to pick from or narrow down.
        const all = d.rows || [];
        setPicked(new Set(all.length <= (d.limit || 200) ? all.map((r) => r.key) : []));
      })
      .catch((e) => { setData({ rows: [], counts: {}, categories: [] }); toast.error(formatApiError(e.response?.data?.detail) || "Couldn't load stock"); });
  }, [filters]);
  useEffect(() => {
    setData(null);
    const t = setTimeout(load, 250);
    return () => clearTimeout(t);
  }, [load]);

  const rows = data?.rows || [];
  const chosen = rows.filter((r) => picked.has(r.key));
  const limit = data?.limit || 200;
  const allPicked = rows.length > 0 && chosen.length === rows.length && rows.length <= limit;
  const toggle = (key) => setPicked((s) => { const n = new Set(s); n.has(key) ? n.delete(key) : n.add(key); return n; });

  const submit = async (e) => {
    e.preventDefault();
    if (!chosen.length) return;
    setMaking(true);
    try {
      // Everything listed ticked = "everything matching": making it again later picks up new stock and new orders.
      const body = { ...form, intro: form.intro ?? undefined, filters, all_matching: allPicked, keys: chosen.map((r) => r.key) };
      const { data: cat } = await api.post("/stock-catalogue", body, { timeout: 300000 });
      toast.success("Catalogue made");
      setMade(cat);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail) || "Couldn't make the catalogue");
    } finally { setMaking(false); }
  };

  return (
    <>
      <Topbar title="Stock & incoming catalogue"
              subtitle={data ? `${data.counts?.stock || 0} in stock · ${data.counts?.incoming || 0} arriving` : "Loading…"} />
      <SectionTabs group="catalogues" />
      <div className="p-4 sm:p-6 grid grid-cols-1 lg:grid-cols-[1fr_20rem] gap-4" data-testid="stock-catalogue-page">
        <div className="space-y-3 min-w-0">
          <p className="text-sm text-[var(--color-text-muted)]">
            Furniture ready in the store (pieces not held by an order) and furniture still on its way on issued purchase orders.
            Each product prints with its picture, price before GST and an <b>In stock</b> or <b>Arriving by …</b> label. Vendor names, codes and landing prices are never printed.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search products…" aria-label="Search products"
                   className={`${field} w-full sm:w-56`} data-testid="stockcat-search" />
            <select value={division} onChange={(e) => { setDivision(e.target.value); setCategory(""); }} className={field} aria-label="Division" data-testid="stockcat-division">
              <option value="All">All divisions</option>
              {divisions.map((d) => <option key={d.id || d.slug} value={d.slug}>{d.slug}</option>)}
            </select>
            <select value={category} onChange={(e) => setCategory(e.target.value)} className={field} aria-label="Category" data-testid="stockcat-category">
              <option value="">All categories</option>
              {(data?.categories || []).map((c) => <option key={c.name} value={c.name}>{c.name} ({c.count})</option>)}
            </select>
            <div className="inline-flex rounded-lg border border-[var(--color-border)] overflow-hidden text-sm" role="radiogroup" aria-label="Availability">
              {KINDS.map(([k, l]) => (
                <button key={k || "both"} type="button" role="radio" aria-checked={kind === k} onClick={() => setKind(k)}
                        className={`px-3 py-1.5 ${kind === k ? "bg-[var(--color-primary)] text-white" : "bg-[var(--color-surface)]"}`}
                        data-testid={`stockcat-kind-${k || "both"}`}>{l}</button>
              ))}
            </div>
          </div>

          {data === null ? <div className="text-sm text-[var(--color-text-muted)]">Loading…</div> : !rows.length ? (
            <div className="rounded-xl border border-dashed border-[var(--color-border)] p-10 text-center text-sm text-[var(--color-text-muted)]" data-testid="stockcat-empty">
              Nothing in stock or on its way matches. Products arrive here when they have free pieces in Stock, or sit on an issued purchase order not yet received.
            </div>
          ) : (
            <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] overflow-hidden">
              <label className="flex items-center gap-2 px-3 py-2 border-b border-[var(--color-border)] text-sm bg-[var(--color-surface-muted,#f7f7f7)]">
                <input type="checkbox" checked={chosen.length > 0 && chosen.length === Math.min(rows.length, limit)}
                       onChange={() => setPicked(chosen.length ? new Set() : new Set(rows.slice(0, limit).map((r) => r.key)))} data-testid="stockcat-all" />
                <span className="font-medium">{chosen.length} of {rows.length} picked</span>
                {rows.length > limit && <span className="text-[var(--color-text-muted)]">· a catalogue holds up to {limit}: narrow by category or availability, or pick them</span>}
              </label>
              <ul className="divide-y divide-[var(--color-border)]">
                {rows.map((r) => (
                  <li key={r.key}>
                    <label className="flex items-center gap-3 px-3 py-2 cursor-pointer hover:bg-[var(--color-surface-muted,#f7f7f7)]" data-testid={`stockcat-row-${r.key}`}>
                      <input type="checkbox" checked={picked.has(r.key)} onChange={() => toggle(r.key)} />
                      {r.thumb ? <img src={r.thumb} alt="" className="w-12 h-12 object-cover rounded-md shrink-0 bg-[var(--color-surface-muted)]" />
                        : <span className="w-12 h-12 rounded-md shrink-0 bg-[var(--color-surface-muted,#f1f1f1)] inline-flex items-center justify-center text-[var(--color-text-muted)]"><Boxes size={16} /></span>}
                      <span className="min-w-0 flex-1">
                        <span className="block font-medium truncate">{r.name}</span>
                        <span className="block text-xs text-[var(--color-text-muted)] truncate">
                          {[r.sku || "New product · code given on arrival", r.category, r.features?.[0]].filter(Boolean).join(" · ")}
                        </span>
                      </span>
                      <span className="hidden sm:block w-40 shrink-0"><Pill r={r} /></span>
                      <span className="w-24 text-right text-sm shrink-0">{r.price > 0 ? inrFull(r.price) : <span className="text-[var(--color-text-muted)]">On request</span>}</span>
                    </label>
                    <div className="sm:hidden px-3 pb-2 pl-[4.75rem]"><Pill r={r} /></div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <form onSubmit={submit} className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 space-y-3 self-start lg:sticky lg:top-4" data-testid="stockcat-form">
          <div className="font-semibold">Make the catalogue</div>
          <label className="block text-sm space-y-1"><span className="font-medium">Title</span>
            <input className={`${field} w-full`} value={form.title} onChange={(e) => set({ title: e.target.value })} required data-testid="stockcat-title" /></label>
          <label className="block text-sm space-y-1"><span className="font-medium">Subtitle</span>
            <input className={`${field} w-full`} value={form.subtitle} onChange={(e) => set({ subtitle: e.target.value })} placeholder="e.g. Living room · for Ar. Meera" /></label>
          <label className="block text-sm space-y-1"><span className="font-medium">About us (first page)</span>
            <textarea className={`${field} w-full min-h-[8rem] text-xs leading-relaxed`} value={form.intro ?? ""} maxLength={1500}
                      onChange={(e) => set({ intro: e.target.value })} placeholder="A few lines about the company (leave empty to leave it out)"
                      data-testid="stockcat-intro" />
            <span className="block text-xs text-[var(--color-text-muted)]">Printed on the first page with a short note of what is in stock and arriving; the product pictures follow. Leave a blank line between paragraphs; empty leaves it out. Every picture carries the logo as a watermark.</span></label>
          <div className="space-y-1.5 text-sm">
            <label className="flex items-center gap-2"><input type="checkbox" checked={form.show_prices} onChange={(e) => set({ show_prices: e.target.checked })} data-testid="stockcat-prices" /> Show prices (before GST)</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={form.show_quantities} onChange={(e) => set({ show_quantities: e.target.checked })} data-testid="stockcat-qty" /> Show how many pieces</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={form.audience === "internal"}
                                                              onChange={(e) => set({ audience: e.target.checked ? "internal" : "external" })} /> Staff only (can't be shared outside)</label>
          </div>
          <p className="text-xs text-[var(--color-text-muted)]">
            {allPicked ? "Everything listed is picked, so “Make again” on the Catalogues page will also add new stock and new orders that match."
              : "“Make again” on the Catalogues page will refresh these products and drop any that have sold out."}
          </p>
          <button type="submit" className="lx-btn lx-btn-brand w-full inline-flex items-center justify-center gap-1" disabled={making || !chosen.length || chosen.length > limit} data-testid="stockcat-submit">
            {making ? <><Loader2 size={14} className="animate-spin" /> Making…</> : <><Layers size={14} /> {chosen.length > limit ? `Pick ${limit} or fewer` : `Make catalogue of ${chosen.length}`}</>}
          </button>
        </form>
      </div>
      {made && <MadeDialog catalogue={made} onClose={() => setMade(null)} onCatalogues={() => navigate("/catalogues")} />}
    </>
  );
}

function MadeDialog({ catalogue, onClose, onCatalogues }) {
  const [sharing, setSharing] = useState(false);
  if (sharing) return <ShareDialog catalogue={catalogue} onClose={onClose} />;
  return (
    <Modal title={`“${catalogue.title}” is ready`} onClose={onClose} testid="stockcat-made">
      <div className="p-5 space-y-3 text-sm">
        <p>{catalogue.stock_count} in stock · {catalogue.incoming_count} arriving. It's on the Catalogues page; share links always open its newest version.</p>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={() => openCatalogueFile(catalogue)} data-testid="stockcat-open"><BookOpen size={14} /> Open PDF</button>
          <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={() => openCatalogueFile(catalogue, true)} data-testid="stockcat-pdf"><Download size={14} /> Download PDF</button>
          {catalogue.pptx_url && (
            <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={() => downloadPptx(catalogue)} data-testid="stockcat-pptx"><Presentation size={14} /> Download PowerPoint</button>
          )}
          {catalogue.audience === "external" && (
            <button type="button" className="lx-btn lx-btn-brand inline-flex items-center gap-1" onClick={() => setSharing(true)}><Share2 size={14} /> Share with a customer or architect</button>
          )}
          <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={onCatalogues}><Boxes size={14} /> Catalogues</button>
        </div>
      </div>
    </Modal>
  );
}
