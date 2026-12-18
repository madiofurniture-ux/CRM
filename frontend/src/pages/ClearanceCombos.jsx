import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Boxes, EyeOff, Eye, FileDown, Layers, Loader2, MessageCircle, Percent, RefreshCw, Settings2, Tag } from "lucide-react";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import Modal from "@/components/products/ProductModal";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import NameOnlyCustomer from "@/components/NameOnlyCustomer";
import { openCatalogueFile } from "@/components/CatalogueShare";
import { useAuth } from "@/context/AuthContext";
import api, { formatApiError } from "@/lib/api";
import { downloadPdf } from "@/lib/pdf";
import { fmtDate, inrFull } from "@/lib/format";

const field = "px-3 py-2 rounded-lg bg-[var(--color-surface)] border border-[var(--color-border)] text-sm";
const STATUSES = ["Active", "Hidden", "Sold out", "Dropped", "All"];
const errText = (e, fallback) => formatApiError(e?.response?.data?.detail) || fallback;
const rid = () => (window.crypto?.randomUUID ? window.crypto.randomUUID() : `${Date.now()}-${Math.random()}`);

/** How old the oldest piece in the combo is, in words staff use. */
export function ageText(days) {
  const d = Number(days) || 0;
  if (d >= 365) return `${Math.floor(d / 365)} yr ${Math.floor((d % 365) / 30)} mo in store`;
  if (d >= 60) return `${Math.floor(d / 30)} months in store`;
  if (d > 0) return `${d} days in store`;
  return "Age not recorded";
}

/** Stock clearance combos (docs/CLEARANCE_COMBOS.md): sets made from furniture already in the store, priced into
 * bands, rebuilt on their own as stock sells or prices change. Selling prices for everyone with stock or quotes;
 * landing cost and margin only for the admin and the people who may see landing prices. */
export default function ClearanceCombos() {
  const navigate = useNavigate();
  const { user } = useAuth() || {};
  const [status, setStatus] = useState("Active");
  const [band, setBand] = useState("");
  const [recipe, setRecipe] = useState("");
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState("");
  const [quoteFor, setQuoteFor] = useState(null);
  const [priceFor, setPriceFor] = useState(null);
  const [settingsOpen, setSettingsOpen] = useState(false);

  const load = useCallback(() => {
    const qs = new URLSearchParams({ status, band, recipe });
    return api.get(`/clearance/combos?${qs}`, { skipCache: true })
      .then(({ data: d }) => setData(d))
      .catch((e) => { setData({ rows: [], counts: {}, bands: [], recipes: {} }); toast.error(errText(e, "Couldn't load the combos")); });
  }, [status, band, recipe]);
  useEffect(() => { setData(null); load(); }, [load]);

  const rows = data?.rows || [];
  const manage = Boolean(data?.can_manage);
  const isAdmin = user?.role === "admin" || user?.is_admin;

  const rebuild = async () => {
    setBusy("rebuild");
    try {
      const { data: r } = await api.post("/clearance/combos/rebuild");
      const c = r.counts || {};
      toast.success(`Combos rebuilt: ${c.new || 0} new, ${c.updated || 0} updated, ${c.sold_out || 0} sold out`);
      await load();
    } catch (e) { toast.error(errText(e, "Couldn't rebuild")); } finally { setBusy(""); }
  };
  const setCombo = async (c, body, ok) => {
    setBusy(c.id);
    try { await api.put(`/clearance/combos/${c.id}`, body); toast.success(ok); await load(); }
    catch (e) { toast.error(errText(e, "Couldn't change the combo")); } finally { setBusy(""); }
  };
  const whatsapp = async (c) => {
    try {
      const { data: d } = await api.get(`/clearance/combos/${c.id}/share-text`);
      window.open(`https://wa.me/?text=${encodeURIComponent(d.text)}`, "_blank", "noopener");
    } catch (e) { toast.error(errText(e, "Couldn't get the message")); }
  };
  const sheet = async (c) => {
    setBusy(`pdf-${c.id}`);
    try { await downloadPdf(`/clearance/combos/${c.id}/pdf`, `${c.code}.pdf`); }
    catch (e) { toast.error(errText(e, "Couldn't make the offer sheet")); } finally { setBusy(""); }
  };
  const catalogue = async () => {
    setBusy("catalogue");
    try {
      const { data: cat } = await api.post("/clearance/catalogue", {}, { timeout: 300000 });
      toast.success("Offer catalogue made. It's on the Catalogues page and refreshes as combos change.");
      openCatalogueFile(cat);
    } catch (e) { toast.error(errText(e, "Couldn't make the offer catalogue")); } finally { setBusy(""); }
  };

  const subtitle = data ? `${data.counts?.Active || 0} active · ${data.counts?.["Sold out"] || 0} sold out`
    + (data.refreshed_at ? ` · rebuilt ${fmtDate(data.refreshed_at)}` : "") : "Loading…";

  return (
    <>
      <Topbar title="Stock clearance combos" subtitle={subtitle} />
      <SectionTabs group="catalogues" />
      <div className="p-4 sm:p-6 space-y-3" data-testid="clearance-page">
        <p className="text-sm text-[var(--color-text-muted)]">
          Ready sets made from furniture already in the store, oldest stock first, priced under each band. The list rebuilds
          itself every few hours and whenever stock sells or prices change. Prices are before GST. {manage
            ? "Landing cost and margin show only to you and the people who may see landing prices."
            : "Landing prices are never shown here or on the offer sheets."}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-[var(--color-border)] overflow-hidden text-sm" role="tablist" aria-label="Status">
            {STATUSES.map((s) => (
              <button key={s} type="button" role="tab" aria-selected={status === s} onClick={() => setStatus(s)}
                      className={`px-3 py-1.5 ${status === s ? "bg-[var(--color-primary)] text-white" : "bg-[var(--color-surface)]"}`}
                      data-testid={`clr-status-${s}`}>{s}{data?.counts?.[s] ? ` (${data.counts[s]})` : ""}</button>
            ))}
          </div>
          <select value={band} onChange={(e) => setBand(e.target.value)} className={field} aria-label="Price band" data-testid="clr-band">
            <option value="">All price bands</option>
            {(data?.bands || []).map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}
          </select>
          <select value={recipe} onChange={(e) => setRecipe(e.target.value)} className={field} aria-label="Kind of combo" data-testid="clr-recipe">
            <option value="">All kinds</option>
            {Object.entries(data?.recipes || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <div className="flex flex-wrap gap-2 ml-auto">
            <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={catalogue} disabled={busy === "catalogue" || !rows.length}
                    title="One catalogue of every active combo, kept on the Catalogues page. Its share links follow the newest version." data-testid="clr-catalogue">
              {busy === "catalogue" ? <Loader2 size={14} className="animate-spin" /> : <Layers size={14} />} Offer catalogue</button>
            {manage && (
              <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={rebuild} disabled={busy === "rebuild"} data-testid="clr-rebuild">
                {busy === "rebuild" ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />} Rebuild now</button>
            )}
            {manage && (
              <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={() => setSettingsOpen(true)} data-testid="clr-settings">
                <Settings2 size={14} /> Margins &amp; bands</button>
            )}
          </div>
        </div>

        {data === null ? <div className="text-sm text-[var(--color-text-muted)]">Loading…</div> : !rows.length ? (
          <div className="rounded-xl border border-dashed border-[var(--color-border)] p-10 text-center text-sm text-[var(--color-text-muted)]" data-testid="clr-empty">
            No combos here. Combos come from free Furniture pieces in stock with an MRP: dining tables with chairs,
            beds with mattresses, and sofas or recliners with a centre table.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {rows.map((c) => (
              <ComboCard key={c.id} c={c} busy={busy} manage={manage}
                         onSheet={() => sheet(c)} onWhatsApp={() => whatsapp(c)} onQuote={() => setQuoteFor(c)}
                         onHide={() => setCombo(c, { status: c.status === "Hidden" ? "Active" : "Hidden" }, c.status === "Hidden" ? "Combo shown again" : "Combo hidden")}
                         onPrice={() => setPriceFor(c)} />
            ))}
          </div>
        )}
        <p className="text-xs text-[var(--color-text-muted)]">
          Offer sheets and the offer catalogue stay inside the CRM until someone shares them from the Catalogues page or by WhatsApp.
          Nothing goes on madio.in. <button type="button" className="underline" onClick={() => navigate("/catalogues")}>Catalogues</button>
        </p>
      </div>
      {quoteFor && <QuoteDialog combo={quoteFor} onClose={() => setQuoteFor(null)} />}
      {priceFor && <PriceDialog combo={priceFor} onClose={() => setPriceFor(null)}
                                onSave={(price) => { setPriceFor(null); setCombo(priceFor, { price }, price === "" ? "Back to the worked-out price" : "Price set"); }} />}
      {settingsOpen && <SettingsDialog isAdmin={isAdmin} onClose={() => setSettingsOpen(false)} onSaved={() => { setSettingsOpen(false); load(); }} />}
    </>
  );
}

function ComboCard({ c, busy, manage, onSheet, onWhatsApp, onQuote, onHide, onPrice }) {
  const m = c.margin;
  const thumbs = (c.thumbs || []).filter(Boolean).slice(0, 3);
  return (
    <article className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 flex flex-col gap-2" data-testid={`clr-card-${c.code}`}>
      <div className="flex gap-1">
        {thumbs.length ? thumbs.map((t, i) => <img key={i} src={t} alt="" className="w-16 h-16 object-cover rounded-md bg-[var(--color-surface-muted)]" />)
          : <span className="w-16 h-16 rounded-md bg-[var(--color-surface-muted,#f1f1f1)] inline-flex items-center justify-center text-[var(--color-text-muted)]"><Boxes size={18} /></span>}
      </div>
      <div className="min-w-0">
        <div className="text-xs text-[var(--color-text-muted)]">{c.code} · {c.band_label}{c.status !== "Active" ? ` · ${c.status}` : ""}</div>
        <div className="font-semibold leading-snug">{c.title}</div>
        <ul className="text-xs text-[var(--color-text-muted)] mt-1 space-y-0.5">
          {(c.parts || []).map((p) => <li key={p.sku}>{p.qty} × {p.name} <span className="opacity-70">({p.sku})</span></li>)}
        </ul>
      </div>
      <div className="flex items-baseline gap-2">
        <span className="text-xl font-bold">{inrFull(c.price)}</span>
        <span className="text-xs line-through text-[var(--color-text-muted)]">{inrFull(c.list_total)}</span>
        <span className="tone-pill tone-pill--won" data-tone="won">{Math.round(c.saving_pct)}% off</span>
        {c.price_override && <span className="text-xs text-[var(--color-text-muted)]">price set by hand</span>}
      </div>
      <div className="text-xs text-[var(--color-text-muted)]">{c.sets_free} set{c.sets_free === 1 ? "" : "s"} free · {ageText(c.age_days)} · + GST</div>
      {manage && m && (
        m.status === "unknown" ? (
          <div className="text-xs rounded-md px-2 py-1 bg-amber-50 text-amber-800" data-testid={`clr-margin-${c.code}`}>
            <Percent size={11} className="inline" /> Margin not known: a piece has no landing price
          </div>
        ) : (
          <div className={`text-xs rounded-md px-2 py-1 ${m.status === "below" ? "bg-red-50 text-red-700" : "bg-emerald-50 text-emerald-800"}`} data-testid={`clr-margin-${c.code}`}>
            <Percent size={11} className="inline" /> Margin {m.net_pct}% after costs (landing {inrFull(m.cost)})
            {m.status === "below" ? ` · below your lowest allowed ${m.floor_pct}%` : ` · lowest allowed ${m.floor_pct}%`}
          </div>
        )
      )}
      <div className="flex flex-wrap gap-1.5 mt-auto pt-1">
        <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={onSheet} disabled={busy === `pdf-${c.id}`} data-testid={`clr-pdf-${c.code}`}>
          <FileDown size={13} /> Offer sheet</button>
        <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={onWhatsApp} data-testid={`clr-wa-${c.code}`}>
          <MessageCircle size={13} /> WhatsApp</button>
        <button type="button" className="lx-btn lx-btn-brand inline-flex items-center gap-1" onClick={onQuote} disabled={c.status !== "Active"} data-testid={`clr-quote-${c.code}`}>
          Make quotation</button>
        {manage && (
          <>
            <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={onPrice} data-testid={`clr-price-${c.code}`}><Tag size={13} /> Price</button>
            {(c.status === "Active" || c.status === "Hidden") && (
              <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={onHide} disabled={busy === c.id} data-testid={`clr-hide-${c.code}`}>
                {c.status === "Hidden" ? <><Eye size={13} /> Show</> : <><EyeOff size={13} /> Hide</>}</button>
            )}
          </>
        )}
      </div>
    </article>
  );
}

function QuoteDialog({ combo, onClose }) {
  const [customer, setCustomer] = useState({ id: "", project: "", name: "" });
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState(null);
  const reqId = useRef(rid());
  useEffect(() => { reqId.current = rid(); }, [customer]);
  const ready = Boolean(customer.id || customer.name);
  const make = async () => {
    if (!ready || saving) return;
    setSaving(true);
    try {
      const body = { client_request_id: reqId.current };
      if (customer.id) Object.assign(body, { customer_id: customer.id, project_id: customer.project || "" });
      else body.customer_name = customer.name;
      const { data } = await api.post(`/clearance/combos/${combo.id}/request-quotation`, body);
      setDone(data);
      toast.success(data.created ? "Draft quotation made" : "This quotation was already made");
    } catch (e) { toast.error(errText(e, "Couldn't make the quotation")); } finally { setSaving(false); }
  };
  return (
    <Modal title={`Quotation for ${combo.title}`} onClose={onClose} testid="clr-quote-dialog">
      <div className="p-5 space-y-3 text-sm">
        <p>A draft Furniture quotation with one line for each piece, discounted so the total is {inrFull(combo.price)} before GST.</p>
        <CustomerProjectPicker customerId={customer.id} projectId={customer.project} compact
                               onChange={({ customer: c, project }) => setCustomer({ id: c?.id || "", project: project?.id || "", name: "" })} />
        {!customer.id && <NameOnlyCustomer value={customer.name} testid="clr-name-only" onSave={(n) => setCustomer({ id: "", project: "", name: n })} />}
        <button type="button" disabled={!ready || saving} onClick={make} className="lx-btn lx-btn-brand w-full justify-center inline-flex items-center gap-1" data-testid="clr-quote-make">
          {saving ? <><Loader2 size={14} className="animate-spin" /> Making…</> : "Make draft quotation"}</button>
        {done?.quote && (
          <div className="text-xs">
            Quotation {done.quote.quote_no} is a draft. <Link to={`/quotes/ws/${done.quote.id}`} className="underline font-medium">Open it</Link>
            {(done.quote.reasons || []).map((r) => <div key={r} className="text-amber-700">{r}</div>)}
          </div>
        )}
      </div>
    </Modal>
  );
}

function PriceDialog({ combo, onClose, onSave }) {
  const [price, setPrice] = useState(combo.price_override ? String(combo.price) : "");
  return (
    <Modal title={`Offer price for ${combo.code}`} onClose={onClose} testid="clr-price-dialog">
      <form className="p-5 space-y-3 text-sm" onSubmit={(e) => { e.preventDefault(); onSave(price.trim() === "" ? "" : Number(price)); }}>
        <p>Worked-out price {inrFull(combo.price)} against a list total of {inrFull(combo.list_total)}. A price you type stays through rebuilds until you clear it.</p>
        <input className={`${field} w-full`} inputMode="numeric" value={price} onChange={(e) => setPrice(e.target.value.replace(/[^\d.]/g, ""))}
               placeholder="Leave empty for the worked-out price" aria-label="Offer price" data-testid="clr-price-input" />
        <button type="submit" className="lx-btn lx-btn-brand w-full justify-center" data-testid="clr-price-save">Save</button>
      </form>
    </Modal>
  );
}

function SettingsDialog({ isAdmin, onClose, onSaved }) {
  const [s, setS] = useState(null);
  const [recipes, setRecipes] = useState({});
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    Promise.all([api.get("/clearance/settings", { skipCache: true }), api.get("/clearance/combos?status=All", { skipCache: true })])
      .then(([a, b]) => { setS({ ...a.data, bands: (a.data.bands || []).join(", ") }); setRecipes(b.data.recipes || {}); })
      .catch((e) => { toast.error(errText(e, "Couldn't load the settings")); onClose(); });
  }, [onClose]);
  if (!s) return null;
  const num = (k) => (e) => setS((x) => ({ ...x, [k]: e.target.value }));
  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const body = { ...s, bands: String(s.bands).split(",").map((b) => Number(b.replace(/[^\d.]/g, ""))).filter(Boolean) };
      await api.put("/clearance/settings", body);
      toast.success("Saved, and the combos were rebuilt");
      onSaved();
    } catch (err) { toast.error(errText(err, "Couldn't save")); } finally { setSaving(false); }
  };
  const row = (k, label, hint) => (
    <label className="block space-y-1"><span className="font-medium">{label}</span>
      <input className={`${field} w-full`} value={s[k] ?? ""} onChange={num(k)} disabled={!isAdmin} data-testid={`clr-set-${k}`} />
      {hint && <span className="block text-xs text-[var(--color-text-muted)]">{hint}</span>}</label>
  );
  return (
    <Modal title="Margins and price bands" onClose={onClose} testid="clr-settings-dialog">
      <form className="p-5 space-y-3 text-sm" onSubmit={save}>
        {!isAdmin && <p className="text-amber-700">Only the admin can change these.</p>}
        {row("discount_pct", "Clearance discount off MRP (%)", "Combos are priced at the MRP total less this, then rounded down to a price that reads well.")}
        {row("max_discount_pct", "Most off MRP (%)", "A combo just over a band is pulled under it only if that stays within this much off MRP.")}
        {row("margin_floor_pct", "Lowest allowed margin (%)", "When every piece has a landing price, no combo is priced below this. A price typed by hand below it is flagged in red.")}
        {row("oc_pct", "Commission and other costs (% of price)")}
        {row("delivery_pct", "Delivery and fitting (% of price)")}
        {row("min_saving_pct", "Smallest saving worth offering (%)")}
        {row("min_age_days", "Only stock older than (days)", "0 takes every free piece, oldest first.")}
        {row("bands", "Price bands (₹, before GST)", "For example 100000, 150000, 200000.")}
        <fieldset className="space-y-1"><legend className="font-medium">Kinds of combo</legend>
          {Object.entries(recipes).map(([k, v]) => (
            <label key={k} className="flex items-center gap-2">
              <input type="checkbox" disabled={!isAdmin} checked={(s.recipes || []).includes(k)}
                     onChange={(e) => setS((x) => ({ ...x, recipes: e.target.checked ? [...(x.recipes || []), k] : (x.recipes || []).filter((r) => r !== k) }))} /> {v}
            </label>
          ))}
        </fieldset>
        <label className="flex items-center gap-2"><input type="checkbox" disabled={!isAdmin} checked={Boolean(s.auto)} onChange={(e) => setS((x) => ({ ...x, auto: e.target.checked }))} />
          Rebuild on its own every few hours and refresh the offer catalogue</label>
        {isAdmin && <button type="submit" disabled={saving} className="lx-btn lx-btn-brand w-full justify-center" data-testid="clr-set-save">{saving ? "Saving…" : "Save and rebuild"}</button>}
      </form>
    </Modal>
  );
}
