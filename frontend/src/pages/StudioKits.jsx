import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Archive, Copy, CopyPlus, FileDown, Images, LayoutTemplate, Link2, MessageCircle, PackageOpen, Plus, Send, Trash2, Upload, X } from "lucide-react";
import api from "@/lib/api";
import { downloadPdf } from "@/lib/pdf";
import Topbar from "@/components/Topbar";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import NameOnlyCustomer from "@/components/NameOnlyCustomer";
import ProductImage from "@/components/studio/ProductImage";
import ArchitectPicker from "@/components/ArchitectPicker";
import { errText, isConflict, money, requestId } from "@/components/studio/studioUtils";

/** /architect-studio/kits (list) and /architect-studio/kits/:id (builder, price card, quotation, PDF).
 * docs/STUDIO_KITS.md. Landing-price holders build and publish kits; everyone who sees products reads published
 * ones; people who make quotations turn a kit into a draft quotation. */
export default function StudioKits() {
  const { id } = useParams();
  return id ? <KitDetail key={id} id={id} /> : <KitList />;
}

const FLAT_TYPES = ["1BHK", "2BHK", "3BHK", "4BHK", "Villa"];
const RANGES = ["Value", "Premium"];
const ROOMS = ["Living room", "Dining", "Master bedroom", "Bedroom 2", "Bedroom 3", "Kids' bedroom", "Study", "Balcony"];
const field = "min-h-[40px] px-3 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm text-[var(--color-text)]";
const btn = "min-h-[40px] px-3 inline-flex items-center gap-1 rounded border border-[var(--color-border)] text-sm disabled:opacity-50";
const primary = "min-h-[40px] px-3 inline-flex items-center gap-1 rounded bg-[var(--color-primary)] text-white text-sm font-semibold disabled:opacity-50";
const STATUS_TONE = { Draft: "bg-amber-100 text-amber-900", Published: "bg-emerald-100 text-emerald-900", Retired: "bg-black/10" };

function StatusPill({ status }) {
  return <span className={`text-[11px] px-2 py-0.5 rounded-full ${STATUS_TONE[status] || ""}`}>{status}</span>;
}

const BAND_TONE = { within: "bg-emerald-100 text-emerald-900", below: "bg-sky-100 text-sky-900", above: "bg-amber-100 text-amber-900" };
const BAND_SHORT = { within: "In the band", below: "Below the band", above: "Above the band" };
function BandPill({ status }) {
  return <span className={`text-[11px] px-2 py-0.5 rounded-full ${BAND_TONE[status] || ""}`}>{BAND_SHORT[status] || status}</span>;
}

/** Landing-price holders: the four combos the CRM builds by itself (2BHK and 3BHK, static and recliner), taking
 * pieces from the preferred collection first (Living Concepts, registered as Kraft International VE36, unless an
 * admin chooses another) and the rest of the furniture for what it lacks. A combo someone edits or publishes is
 * theirs and is never rebuilt. See docs/STUDIO_KITS.md. */
function AutoCombos({ onBuilt }) {
  const [meta, setMeta] = useState(null);
  const [busy, setBusy] = useState(false);
  const read = useCallback(() => {
    api.get("/studio/kits/templates", { skipCache: true }).then(({ data }) => setMeta(data)).catch(() => setMeta(null));
  }, []);
  useEffect(() => { read(); }, [read]);
  const rebuild = async (body = {}) => {
    if (busy) return;
    setBusy(true);
    try {
      const { data } = await api.post("/studio/kits/auto-combos", body);
      const n = data.counts || {};
      toast.success(`Combos rebuilt: ${n.made || 0} new, ${n.updated || 0} updated${n.kept ? `, ${n.kept} left as people changed them` : ""}.`);
      onBuilt();
      read();
    } catch (x) { toast.error(errText(x)); } finally { setBusy(false); }
  };
  if (!meta?.auto) return null;
  const a = meta.auto;
  const coll = meta.collections.find((c) => c.id === a.collection);
  const when = a.refreshed_at ? new Date(a.refreshed_at).toLocaleString() : "";
  return (
    <div className="max-w-3xl rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-2" data-testid="kit-auto-combos">
      <div className="text-sm font-semibold inline-flex items-center gap-1"><LayoutTemplate size={14} /> Combos that build themselves</div>
      <p className="text-xs text-[var(--color-text-muted)]">
        The CRM keeps four draft combos ready: 2BHK and 3BHK, with static or recliner sofas, priced for {money(meta.band.min)} to {money(meta.band.max)} before
        GST. {coll ? `Pieces come from ${coll.label} first (${coll.products} products), and the rest of the furniture fills what it lacks.`
          : a.collection ? "The preferred collection has no furniture with a price yet, so every piece comes from all furniture."
            : "Every piece comes from all furniture."} They rebuild when the catalogue changes. Edit or publish one and it stays as you left it.
        {when ? ` Last built ${when}.` : ""}
      </p>
      <div className="flex flex-wrap items-end gap-2">
        {a.can_choose && (
          <label className="text-xs text-[var(--color-text-muted)]">Take pieces first from
            <select value={a.chosen} disabled={busy} onChange={(e) => rebuild({ collection: e.target.value })} className={`${field} mt-1 block`}>
              <option value="">Living Concepts (found by itself)</option>
              <option value="none">No preference: all furniture</option>
              {meta.collections.map((c) => <option key={c.id} value={c.id}>{c.label} ({c.products})</option>)}
            </select>
          </label>
        )}
        <button type="button" disabled={busy} onClick={() => rebuild()} className={btn}>{busy ? "Building…" : "Rebuild now"}</button>
        <Link to="/virtual-catalogue?import=1" className={btn}><Upload size={14} /> Upload a vendor catalogue</Link>
      </div>
    </div>
  );
}

/** Landing-price holders: make a ready 2BHK / 3BHK combo from one collection (a supplier's catalogue in the
 * Virtual Catalogue, or all furniture), priced to land in the combo band. Makes Draft kits only. */
function ComboMaker({ onMade }) {
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const [meta, setMeta] = useState(null);
  const [f, setF] = useState({ template: "2BHK", sofa_style: "static", collection: "" });
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!open || meta) return;
    api.get("/studio/kits/templates", { skipCache: true }).then(({ data }) => setMeta(data)).catch((e) => toast.error(errText(e)));
  }, [open, meta]);
  const tell = (k) => {
    const left = [...(k.fill?.gaps || []), ...(k.fill?.notes || [])];
    if (left.length) toast.message(`${k.name}: ${left.join("; ")}`);
  };
  const one = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const { data: k } = await api.post("/studio/kits/from-template", f);
      tell(k);
      nav(`/architect-studio/kits/${k.id}/board`, { state: { fill: k.fill } });
    } catch (x) { toast.error(errText(x)); } finally { setBusy(false); }
  };
  const four = async () => {
    if (busy) return;
    setBusy(true);
    let made = 0;
    try {
      for (const template of ["2BHK", "3BHK"]) {
        for (const sofa_style of ["static", "recliner"]) {
          // eslint-disable-next-line no-await-in-loop
          const { data: k } = await api.post("/studio/kits/from-template", { ...f, template, sofa_style });
          made += 1;
          tell(k);
        }
      }
      toast.success(`${made} draft combos made. Check each one, then publish it.`);
    } catch (x) { toast.error(errText(x)); } finally { setBusy(false); if (made) onMade(); }
  };
  const band = meta?.band;
  return (
    <details className="max-w-3xl rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
             onToggle={(e) => setOpen(e.currentTarget.open)} data-testid="kit-combos">
      <summary className="cursor-pointer text-sm font-semibold inline-flex items-center gap-1"><LayoutTemplate size={14} /> Make a ready flat combo</summary>
      {!meta ? <div className="h-16 mt-2 rounded bg-black/5 animate-pulse" aria-busy="true" /> : (
        <div className="mt-3 space-y-3">
          <p className="text-xs text-[var(--color-text-muted)]">
            Picks a 3-seater and a 2-seater sofa, a dining set, a bed for each bedroom and accent chairs from one collection,
            priced to land between {money(band.min)} and {money(band.max)} before GST. Every piece gets swap choices from the same
            collection. The combo is a draft until you publish it.
          </p>
          <div className="grid sm:grid-cols-3 gap-2">
            <label className="text-xs text-[var(--color-text-muted)]">Flat
              <select value={f.template} onChange={(e) => setF({ ...f, template: e.target.value })} className={`${field} mt-1 w-full`}>
                {meta.templates.map((t) => <option key={t.key} value={t.key}>{t.flat_type}: {t.label}</option>)}
              </select>
            </label>
            <label className="text-xs text-[var(--color-text-muted)]">Sofas
              <select value={f.sofa_style} onChange={(e) => setF({ ...f, sofa_style: e.target.value })} className={`${field} mt-1 w-full`}>
                <option value="static">Static sofas</option><option value="recliner">Recliner sofas</option>
              </select>
            </label>
            <label className="text-xs text-[var(--color-text-muted)]">Collection
              <select value={f.collection} onChange={(e) => setF({ ...f, collection: e.target.value })} className={`${field} mt-1 w-full`}>
                <option value="">All furniture</option>
                {meta.collections.map((c) => <option key={c.id} value={c.id}>{c.label} ({c.products})</option>)}
              </select>
            </label>
          </div>
          <ul className="text-xs text-[var(--color-text-muted)] list-disc pl-5">
            {(meta.templates.find((t) => t.key === f.template)?.pieces || []).map((p) => (
              <li key={`${p.room}-${p.label}`}>{p.room}: {p.label}{p.qty > 1 ? ` × ${p.qty}` : ""}{p.optional ? " (optional)" : ""}</li>
            ))}
          </ul>
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={busy} onClick={one} className={primary}><Plus size={14} /> {busy ? "Making…" : "Make this combo"}</button>
            <button type="button" disabled={busy} onClick={four} className={btn}>Make all four (2BHK and 3BHK, static and recliner)</button>
          </div>
        </div>
      )}
    </details>
  );
}

/** Architect portal links (docs/STUDIO_PORTAL.md): a link for one architect or interior designer to the published
 * kits, with selling prices, picture downloads and client sharing. Shown to people who may see architects; making
 * or switching off a link needs Architects edit (the server decides). */
function ArchitectLinks() {
  const [rows, setRows] = useState(null);
  const [allowed, setAllowed] = useState(true);
  const [f, setF] = useState({ architect: null, share_pct: 10, days: 90 });
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => {
    api.get("/studio/partner-links", { skipCache: true }).then(({ data }) => setRows(data.links || []))
      .catch((e) => { if (e?.response?.status === 403) setAllowed(false); else toast.error(errText(e)); });
  }, []);
  useEffect(() => { load(); }, [load]);
  if (!allowed) return null;
  const url = (r) => `${window.location.origin}${r.path}`;
  const make = async () => {
    if (busy || !f.architect?.id) return;
    setBusy(true);
    try {
      const { data } = await api.post("/studio/partner-links", { architect_id: f.architect.id, share_pct: f.share_pct, days: f.days });
      await navigator.clipboard?.writeText(url(data)).catch(() => {});
      toast.success(`Link for ${data.architect_name} made and copied`);
      setF({ ...f, architect: null });
      load();
    } catch (x) { toast.error(errText(x)); } finally { setBusy(false); }
  };
  const stop = async (r) => {
    if (!window.confirm(`Switch off ${r.architect_name}'s link? Their clients' links stop too.`)) return;
    try { await api.delete(`/studio/partner-links/${r.id}`); load(); } catch (x) { toast.error(errText(x)); }
  };
  return (
    <details className="max-w-3xl rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-3" data-testid="kit-architect-links">
      <summary className="cursor-pointer text-sm font-semibold inline-flex items-center gap-1"><Link2 size={14} /> Share kits with an architect</summary>
      <div className="mt-3 space-y-3">
        <p className="text-xs text-[var(--color-text-muted)]">
          The architect or interior designer gets a link to every published kit with its price before GST (never landing
          prices), can download product pictures for their renders and share a kit with their client. A client who asks for
          a quotation becomes a lead with this architect as the Reference.
        </p>
        <div className="grid sm:grid-cols-[1fr_110px_110px_auto] gap-2 items-end">
          <label className="text-xs text-[var(--color-text-muted)]">Architect or interior designer
            <div className="mt-1"><ArchitectPicker id={f.architect?.id || ""} name={f.architect?.name || ""}
              onChange={(a) => setF({ ...f, architect: a?.id ? a : null })} testId="kit-link-architect" /></div>
          </label>
          <label className="text-xs text-[var(--color-text-muted)]">Their share %
            <input type="number" min={0} max={30} value={f.share_pct} onChange={(e) => setF({ ...f, share_pct: e.target.value })} className={`${field} mt-1 w-full`} />
          </label>
          <label className="text-xs text-[var(--color-text-muted)]">Days it lasts
            <input type="number" min={1} max={365} value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} className={`${field} mt-1 w-full`} />
          </label>
          <button type="button" disabled={busy || !f.architect?.id} onClick={make} className={primary}><Plus size={14} /> Make link</button>
        </div>
        {rows && rows.length > 0 && (
          <ul className="divide-y divide-[var(--color-border)] text-sm">
            {rows.map((r) => (
              <li key={r.id} className="py-2 flex flex-wrap items-center gap-2">
                <span className="font-medium">{r.architect_name}</span>
                <span className="text-xs text-[var(--color-text-muted)]">
                  {r.state === "active" ? `until ${String(r.expires_at).slice(0, 10)}` : r.state === "revoked" ? "switched off" : "expired"}
                  {` · ${r.share_pct}% · opened ${r.views || 0} · pictures ${r.downloads || 0} · clients ${r.client_links || 0} · enquiries ${r.enquiries || 0}`}
                </span>
                {r.state === "active" && (
                  <span className="ml-auto flex gap-1">
                    <button type="button" className={btn} onClick={() => navigator.clipboard?.writeText(url(r)).then(() => toast.success("Link copied"))}><Copy size={14} /> Copy</button>
                    <a className={btn} target="_blank" rel="noreferrer"
                       href={`https://wa.me/?text=${encodeURIComponent(`MADIO furniture kits for your projects, with pictures for your renders: ${url(r)}`)}`}>
                      <MessageCircle size={14} /> WhatsApp</a>
                    <button type="button" className={`${btn} text-[var(--color-danger)]`} onClick={() => stop(r)}>Switch off</button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

function KitList() {
  const nav = useNavigate();
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({ name: "", flat_type: "2BHK", range: "Value" });
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    setErr(""); setData(null);
    api.get("/studio/kits", { skipCache: true }).then(({ data: d }) => setData(d)).catch((e) => setErr(errText(e)));
  }, []);
  useEffect(load, [load]);

  const create = async (e) => {
    e.preventDefault();
    if (busy || !form.name.trim()) return;
    setBusy(true);
    try {
      const { data: k } = await api.post("/studio/kits", { ...form, name: form.name.trim(), slots: [] });
      nav(`/architect-studio/kits/${k.id}/board`);
    } catch (x) { toast.error(errText(x)); } finally { setBusy(false); }
  };

  const [flat, setFlat] = useState("");
  const kits = data?.kits;
  const flats = useMemo(() => [...new Set((kits || []).map((k) => k.flat_type).filter(Boolean))], [kits]);
  const shown = (kits || []).filter((k) => !flat || k.flat_type === flat);
  return (
    <>
      <Topbar title="Furniture kits" subtitle="Ready furniture packages for a flat, priced and quoted in one go" />
      <div className="p-4 sm:p-6 space-y-4 pb-24">
        <Link to="/architect-studio" className="text-sm text-[var(--color-primary)]">Back to the Studio</Link>
        {data?.can_manage && (
          <form onSubmit={create} className="flex flex-wrap gap-2 max-w-3xl" data-testid="kit-create">
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} maxLength={120}
                   aria-label="New kit name" placeholder="New kit name, e.g. 2BHK Value" className={`${field} flex-1 min-w-[200px]`} />
            <select aria-label="Flat type" value={form.flat_type} onChange={(e) => setForm({ ...form, flat_type: e.target.value })} className={field}>
              {FLAT_TYPES.map((f) => <option key={f}>{f}</option>)}
            </select>
            <select aria-label="Range" value={form.range} onChange={(e) => setForm({ ...form, range: e.target.value })} className={field}>
              {RANGES.map((r) => <option key={r}>{r}</option>)}
            </select>
            <button type="submit" disabled={busy || !form.name.trim()} className={primary}><Plus size={14} /> {busy ? "Creating…" : "Create on the picture board"}</button>
          </form>
        )}
        {data?.can_manage && <AutoCombos onBuilt={load} />}
        {data?.can_manage && <ComboMaker onMade={load} />}
        <ArchitectLinks />
        {data?.can_set_rules && <KitRules />}
        {err && <ErrorState title="Couldn't load kits" hint={err} onRetry={load} />}
        {!err && !kits && <div className="h-32 rounded bg-black/5 animate-pulse" aria-busy="true" />}
        {kits && kits.length === 0 && (
          <EmptyState icon={PackageOpen} title="No kits yet"
                      hint={data.can_manage ? "Name a kit above, then add its pieces room by room." : "Published kits will show here."} />
        )}
        {flats.length > 1 && (
          <div className="flex flex-wrap gap-1" role="group" aria-label="Flat type">
            {["", ...flats].map((f) => (
              <button key={f || "all"} type="button" onClick={() => setFlat(f)} aria-pressed={flat === f}
                      className={`min-h-[36px] px-3 rounded-full border text-xs ${flat === f ? "bg-[var(--color-primary)] text-white border-transparent" : "border-[var(--color-border)]"}`}>
                {f || "All flats"}
              </button>
            ))}
          </div>
        )}
        {kits && kits.length > 0 && (
          <ul className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {shown.map((k) => (
              <li key={k.id}>
                <Link to={`/architect-studio/kits/${k.id}`}
                      className="block rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3 hover:border-[var(--color-primary)]">
                  {k.cover?.length > 0 && (
                    <div className={`grid ${k.cover.length > 1 ? "grid-cols-2" : "grid-cols-1"} gap-0.5 rounded overflow-hidden mb-2`} aria-hidden="true">
                      {k.cover.slice(0, 4).map((t, i) => <ProductImage key={i} src={t} alt="" ratio={k.cover.length > 1 ? "4 / 3" : "16 / 9"} contain />)}
                    </div>
                  )}
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-mono text-[var(--color-text-muted)]">{k.code} · version {k.version}</span>
                    <StatusPill status={k.status} />
                  </div>
                  <div className="font-semibold text-sm mt-1">{k.name}</div>
                  <div className="text-xs text-[var(--color-text-muted)]">
                    {[k.flat_type, k.range && `${k.range} range`, `${k.pieces} pieces in ${k.slots} slots`].filter(Boolean).join(" · ")}
                  </div>
                  {k.price != null && (
                    <div className="mt-1 flex items-center gap-2 text-sm">
                      <span className="font-semibold">{money(k.price)}</span>
                      <span className="text-[11px] text-[var(--color-text-muted)]">before GST</span>
                      {k.band && <BandPill status={k.band.status} />}
                    </div>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}

function KitDetail({ id }) {
  const nav = useNavigate();
  const navFill = useLocation().state?.fill;
  const [kit, setKit] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState({});
  const [exclude, setExclude] = useState([]);
  const [card, setCard] = useState(null);
  const [prices, setPrices] = useState(true);

  const adopt = useCallback((k) => { setKit(k); setCard(k.card); setSel({}); setExclude([]); }, []);
  const load = useCallback(() => {
    setErr("");
    api.get(`/studio/kits/${id}`, { skipCache: true }).then(({ data }) => adopt(data)).catch((e) => setErr(errText(e, "Couldn't open this kit.")));
  }, [id, adopt]);
  useEffect(load, [load]);

  // Swaps and optional pieces: ask the server for the price of this configuration (nothing is saved).
  const priced = Boolean(kit?.card);
  const selKey = JSON.stringify([sel, exclude]);
  useEffect(() => {
    if (!priced) return undefined;
    let live = true;
    const [s, x] = JSON.parse(selKey);
    if (!Object.keys(s).length && !x.length) return undefined;
    api.post(`/studio/kits/${id}/price`, { selections: s, exclude: x })
      .then(({ data }) => { if (live) setCard(data); })
      .catch((e) => toast.error(errText(e)));
    return () => { live = false; };
  }, [id, priced, selKey]);

  const run = async (fn, okMsg) => {
    if (busy) return null;
    setBusy(true);
    try {
      const { data } = await fn();
      if (data && data.slots) adopt(data);
      if (okMsg) toast.success(okMsg);
      return data;
    } catch (e) {
      toast.error(errText(e));
      if (isConflict(e)) load();
      return null;
    } finally { setBusy(false); }
  };

  if (err) return <><Topbar title="Furniture kit" /><div className="p-4 sm:p-6"><ErrorState title="Couldn't open this kit" hint={err} onRetry={load} /></div></>;
  if (!kit) return <><Topbar title="Furniture kit" /><div className="p-4 sm:p-6"><div className="h-48 rounded bg-black/5 animate-pulse" aria-busy="true" /></div></>;

  const editing = kit.can_manage && kit.status === "Draft";
  const shownCard = Object.keys(sel).length || exclude.length ? card : kit.card;
  const publish = () => run(() => api.post(`/studio/kits/${id}/publish`), "Published");
  const retire = () => window.confirm(`Retire ${kit.code} version ${kit.version}? It stops being offered; quotations already made keep their lines.`)
    && run(() => api.post(`/studio/kits/${id}/retire`), "Retired");
  const newVersion = async () => {
    const d = await run(() => api.post(`/studio/kits/${id}/new-version`), "New draft version made");
    if (d?.id && d.id !== id) nav(`/architect-studio/kits/${d.id}`);
  };
  const del = async () => {
    if (!window.confirm(`Delete the draft “${kit.name}”?`)) return;
    try { await api.delete(`/studio/kits/${id}`); toast.success("Deleted"); nav("/architect-studio/kits"); } catch (e) { toast.error(errText(e)); }
  };
  const pdf = async () => {
    setBusy(true);
    const q = new URLSearchParams({ prices: prices && priced ? "true" : "false", selections: JSON.stringify(sel), exclude: exclude.join(",") });
    try { await downloadPdf(`/studio/kits/${id}/pdf?${q.toString()}`, `${kit.code} v${kit.version} ${kit.name}`); }
    catch (e) { toast.error(errText(e, "Couldn't make the PDF.")); } finally { setBusy(false); }
  };

  return (
    <>
      <Topbar title={kit.name || "Furniture kit"} subtitle={`${kit.code} · version ${kit.version} · ${kit.status}`} />
      <div className="p-4 sm:p-6 space-y-4 pb-24">
        <div className="flex flex-wrap items-center gap-2">
          <Link to="/architect-studio/kits" className={btn}>All kits</Link>
          <button type="button" disabled={busy} onClick={pdf} className={primary}><FileDown size={14} /> Kit PDF</button>
          {priced && (
            <label className="inline-flex items-center gap-1 text-xs min-h-[40px]">
              <input type="checkbox" checked={prices} onChange={(e) => setPrices(e.target.checked)} /> Print prices
            </label>
          )}
          {kit.can_manage && kit.status === "Draft" && <Link to={`/architect-studio/kits/${id}/board`} className={primary}><Images size={14} /> Edit on the picture board</Link>}
          {kit.can_manage && kit.status === "Draft" && <button type="button" disabled={busy} onClick={publish} className={btn}><Send size={14} /> Publish</button>}
          {kit.can_manage && kit.status !== "Draft" && <button type="button" disabled={busy} onClick={newVersion} className={btn}><CopyPlus size={14} /> New version</button>}
          {kit.can_manage && kit.status === "Published" && <button type="button" disabled={busy} onClick={retire} className={btn}><Archive size={14} /> Retire</button>}
          {kit.can_manage && kit.status === "Draft" && !kit.quoted && (
            <button type="button" disabled={busy} onClick={del} className={`${btn} text-[var(--color-danger)] ml-auto`}><Trash2 size={14} /> Delete</button>
          )}
        </div>
        {(() => { const fill = kit.combo || navFill; return fill && kit.status === "Draft" && (fill.gaps?.length > 0 || fill.notes?.length > 0) && (
          <section className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 space-y-1" data-testid="kit-fill-notes">
            <div className="font-semibold text-sm">Check these before you publish</div>
            {[...(fill.gaps || []), ...(fill.notes || [])].map((g) => <div key={g}>{g}</div>)}
          </section>
        ); })()}
        {kit.status === "Published" && kit.can_manage && (
          <p className="text-xs text-[var(--color-text-muted)]">A published kit is locked so quotations always match it. Make a new version to change it.</p>
        )}

        <div className="grid lg:grid-cols-[1fr_340px] gap-4 items-start">
          <div className="space-y-4">
            {editing ? <KitEditor key={kit.revision} kit={kit} busy={busy} onSave={(body) => run(() => api.put(`/studio/kits/${id}`, { ...body, expected_revision: kit.revision }), "Saved")} />
              : <KitFacts kit={kit} />}
            <Configurator kit={kit} sel={sel} setSel={setSel} exclude={exclude} setExclude={setExclude} card={shownCard} />
          </div>
          <div className="space-y-4 lg:sticky lg:top-4">
            {shownCard ? <PriceCard card={shownCard} /> : (
              <div className="rounded-lg border border-[var(--color-border)] p-3 text-xs text-[var(--color-text-muted)]">Prices are shown to people who work on quotations.</div>
            )}
            {kit.can_quote && <QuotePanel kitId={id} sel={sel} exclude={exclude} />}
          </div>
        </div>
      </div>
    </>
  );
}

function KitFacts({ kit }) {
  return (
    <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-1">
      <div className="flex items-center gap-2"><StatusPill status={kit.status} />
        <span className="text-xs text-[var(--color-text-muted)]">{[kit.flat_type, kit.range && `${kit.range} range`].filter(Boolean).join(" · ")}</span>
      </div>
      {kit.description && <p className="text-sm whitespace-pre-line">{kit.description}</p>}
    </section>
  );
}

/** The draft's own fields and its slots. One Save sends everything, guarded by the kit's revision. */
function KitEditor({ kit, busy, onSave }) {
  const [f, setF] = useState(() => ({
    name: kit.name || "", flat_type: kit.flat_type || "", range: kit.range || "Value", description: kit.description || "",
    discount_pct: kit.discount_pct || 0, kit_price: kit.kit_price || 0,
  }));
  const [slots, setSlots] = useState(() => kit.slots.map((s) => ({ ...s })));
  const [names, setNames] = useState(() => Object.fromEntries(Object.entries(kit.products || {}).map(([k, p]) => [k, p.name])));
  const set = (i, patch) => setSlots(slots.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const remember = (p) => setNames((n) => ({ ...n, [p.sku]: p.name }));
  const usePrice = Number(f.kit_price) > 0;

  const save = () => onSave({
    ...f, discount_pct: usePrice ? 0 : Number(f.discount_pct) || 0, kit_price: usePrice ? Number(f.kit_price) : 0,
    slots: slots.map(({ id, label, room, qty, optional, default_sku: d, options, note }) => ({
      id, label, room, qty: Number(qty) || 1, optional: Boolean(optional), default_sku: d, options: options || [], note,
    })),
  });

  return (
    <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-3" data-testid="kit-editor">
      <div className="grid sm:grid-cols-2 gap-2">
        <label className="text-xs text-[var(--color-text-muted)]">Name
          <input value={f.name} maxLength={120} onChange={(e) => setF({ ...f, name: e.target.value })} className={`${field} mt-1 w-full`} />
        </label>
        <div className="grid grid-cols-2 gap-2">
          <label className="text-xs text-[var(--color-text-muted)]">Flat type
            <select value={f.flat_type} onChange={(e) => setF({ ...f, flat_type: e.target.value })} className={`${field} mt-1 w-full`}>
              <option value="">Any</option>{FLAT_TYPES.map((x) => <option key={x}>{x}</option>)}
            </select>
          </label>
          <label className="text-xs text-[var(--color-text-muted)]">Range
            <select value={f.range} onChange={(e) => setF({ ...f, range: e.target.value })} className={`${field} mt-1 w-full`}>
              {RANGES.map((x) => <option key={x}>{x}</option>)}
            </select>
          </label>
        </div>
        <label className="text-xs text-[var(--color-text-muted)] sm:col-span-2">Description (printed on the kit PDF)
          <textarea value={f.description} rows={2} maxLength={1000} onChange={(e) => setF({ ...f, description: e.target.value })}
                    className="mt-1 w-full px-3 py-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm text-[var(--color-text)]" />
        </label>
        <label className="text-xs text-[var(--color-text-muted)]">Kit discount %
          <input type="number" min={0} max={60} step="0.5" value={f.discount_pct} disabled={usePrice}
                 onChange={(e) => setF({ ...f, discount_pct: e.target.value })} className={`${field} mt-1 w-full`} />
        </label>
        <label className="text-xs text-[var(--color-text-muted)]">or kit price before GST (₹)
          <input type="number" min={0} step="1000" value={f.kit_price} onChange={(e) => setF({ ...f, kit_price: e.target.value })} className={`${field} mt-1 w-full`} />
        </label>
      </div>

      <div className="space-y-2">
        <div className="text-sm font-semibold">Pieces</div>
        {slots.length === 0 && <p className="text-xs text-[var(--color-text-muted)]">No pieces yet. Add the first one below.</p>}
        {slots.map((s, i) => (
          <div key={s.id || `new-${i}`} className="rounded border border-[var(--color-border)] p-2 space-y-2" data-testid="kit-slot">
            <div className="grid grid-cols-2 sm:grid-cols-[1.4fr_1fr_70px_auto_auto] gap-2 items-end">
              <label className="text-[11px] text-[var(--color-text-muted)]">Piece
                <input value={s.label} maxLength={60} placeholder="e.g. Master bed" onChange={(e) => set(i, { label: e.target.value })} className={`${field} w-full`} />
              </label>
              <label className="text-[11px] text-[var(--color-text-muted)]">Room
                <input list="kit-rooms" value={s.room} maxLength={40} onChange={(e) => set(i, { room: e.target.value })} className={`${field} w-full`} />
              </label>
              <label className="text-[11px] text-[var(--color-text-muted)]">Qty
                <input type="number" min={1} max={20} value={s.qty} onChange={(e) => set(i, { qty: e.target.value })} className={`${field} w-full`} />
              </label>
              <label className="text-xs inline-flex items-center gap-1 min-h-[40px]">
                <input type="checkbox" checked={Boolean(s.optional)} onChange={(e) => set(i, { optional: e.target.checked })} /> Optional
              </label>
              <button type="button" aria-label="Remove piece" onClick={() => setSlots(slots.filter((_, j) => j !== i))}
                      className="min-h-[40px] px-2 text-[var(--color-danger)]"><Trash2 size={16} /></button>
            </div>
            <div className="text-[11px] text-[var(--color-text-muted)]">Product</div>
            {s.default_sku ? (
              <div className="text-sm"><span className="font-mono text-xs">{s.default_sku}</span> {names[s.default_sku] || ""}
                <button type="button" className="ml-2 text-xs text-[var(--color-primary)]" onClick={() => set(i, { default_sku: "" })}>Change</button>
              </div>
            ) : <ProductPicker onPick={(p) => { remember(p); set(i, { default_sku: p.sku, label: s.label || p.name }); }} />}
            <div className="text-[11px] text-[var(--color-text-muted)]">Can be swapped for ({(s.options || []).length} of 8)</div>
            <div className="flex flex-wrap gap-1">
              {(s.options || []).map((o) => (
                <span key={o} className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded-full bg-black/5">
                  {names[o] || o}
                  <button type="button" aria-label={`Remove ${o}`} onClick={() => set(i, { options: s.options.filter((x) => x !== o) })}><X size={12} /></button>
                </span>
              ))}
            </div>
            {(s.options || []).length < 8 && s.default_sku && (
              <ProductPicker compact onPick={(p) => {
                if (p.sku === s.default_sku || (s.options || []).includes(p.sku)) return;
                remember(p); set(i, { options: [...(s.options || []), p.sku] });
              }} />
            )}
          </div>
        ))}
        <datalist id="kit-rooms">{ROOMS.map((r) => <option key={r} value={r} />)}</datalist>
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={slots.length >= 30}
                  onClick={() => setSlots([...slots, { label: "", room: slots[slots.length - 1]?.room || "Living room", qty: 1, optional: false, default_sku: "", options: [], note: "" }])}
                  className={btn}><Plus size={14} /> Add a piece</button>
          <button type="button" disabled={busy || !f.name.trim()} onClick={save} className={primary}>{busy ? "Saving…" : "Save kit"}</button>
        </div>
      </div>
    </section>
  );
}

/** Search the Studio catalogue (furniture first) and pick one product. */
const RULE_FIELDS = [
  ["margin_floor_pct", "Lowest margin %", "Blank = not decided yet"],
  ["oc_pct", "Architect commission %", ""],
  ["delivery_pct", "Delivery and installation %", ""],
  ["band_min", "Target band from (₹)", ""],
  ["band_max", "Target band to (₹)", ""],
];

/** Administrators only: the company's kit margin rules, read by every kit's margin card. */
function KitRules() {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!open || f) return;
    api.get("/studio/kits/settings", { skipCache: true })
      .then(({ data }) => setF(Object.fromEntries(RULE_FIELDS.map(([k]) => [k, data[k] == null ? "" : String(data[k])]))))
      .catch((e) => toast.error(errText(e)));
  }, [open, f]);
  const save = async (e) => {
    e.preventDefault();
    if (busy || !f) return;
    setBusy(true);
    try {
      const body = Object.fromEntries(RULE_FIELDS.map(([k]) => [k, f[k].trim() === "" ? null : Number(f[k])]));
      const { data } = await api.put("/studio/kits/settings", body);
      setF(Object.fromEntries(RULE_FIELDS.map(([k]) => [k, data[k] == null ? "" : String(data[k])])));
      toast.success("Kit margin rules saved");
    } catch (x) { toast.error(errText(x)); } finally { setBusy(false); }
  };
  return (
    <details className="max-w-3xl rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
             onToggle={(e) => setOpen(e.currentTarget.open)} data-testid="kit-rules">
      <summary className="cursor-pointer text-sm font-semibold">Kit margin rules (administrators)</summary>
      {!f ? <div className="h-16 mt-2 rounded bg-black/5 animate-pulse" aria-busy="true" /> : (
        <form onSubmit={save} className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-2">
          {RULE_FIELDS.map(([k, label, hint]) => (
            <label key={k} className="text-xs text-[var(--color-text-muted)]">{label}
              <input type="number" min="0" step="any" value={f[k]} placeholder={hint}
                     onChange={(e) => setF({ ...f, [k]: e.target.value })} className={`${field} w-full mt-1`} />
            </label>
          ))}
          <div className="sm:col-span-2"><button type="submit" disabled={busy} className={primary}>{busy ? "Saving…" : "Save rules"}</button></div>
        </form>
      )}
    </details>
  );
}

function ProductPicker({ onPick, compact = false }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  useEffect(() => {
    const term = q.trim();
    if (term.length < 2) { setRows([]); return undefined; }
    let live = true;
    const t = setTimeout(() => {
      api.get(`/studio/kits/products?q=${encodeURIComponent(term)}`, { skipCache: true })
        .then(({ data }) => { if (live) setRows(data.items || []); }).catch(() => { if (live) setRows([]); });
    }, 300);
    return () => { live = false; clearTimeout(t); };
  }, [q]);
  return (
    <div className="relative">
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={compact ? "Add a swap choice: search products" : "Search products by name or code"}
             aria-label={compact ? "Search a swap choice" : "Search a product"} className={`${field} w-full`} />
      {rows.length > 0 && (
        <ul className="absolute z-20 mt-1 w-full max-h-72 overflow-auto rounded border border-[var(--color-border)] bg-[var(--color-surface)] shadow">
          {rows.map((p) => (
            <li key={p.sku}>
              <button type="button" onClick={() => { onPick(p); setQ(""); setRows([]); }}
                      className="w-full text-left px-2 py-1.5 flex items-center gap-2 hover:bg-black/5">
                <span className="w-10 shrink-0"><ProductImage src={p.thumb} alt={p.name} ratio="1 / 1" /></span>
                <span className="text-xs"><span className="font-mono">{p.sku}</span> {p.name}{p.price != null ? ` · ${money(p.price)}` : ""}
                  {p.stock && <span className="ml-1 text-[10px] px-1.5 py-0.5 rounded-full bg-black/5">Stock item</span>}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** The kit room by room, with each piece's swap choices and the optional pieces' tick boxes. */
function Configurator({ kit, sel, setSel, exclude, setExclude, card }) {
  const rows = useMemo(() => Object.fromEntries((card?.rows || []).map((r) => [r.slot_id, r])), [card]);
  // What each swap choice would do to the price, and whether the kit stays in its band (prices only).
  const effects = useMemo(() => Object.fromEntries(Object.entries(card?.swaps || {}).map(([sid, list]) => [sid, Object.fromEntries(list.map((e) => [e.sku, e]))])), [card]);
  const optionText = (sid, c) => {
    const name = kit.products?.[c]?.name || c;
    const e = effects[sid]?.[c];
    if (!e) return name;
    const sign = e.delta > 0 ? "+" : e.delta < 0 ? "−" : "";
    return `${name} (${sign}${money(Math.abs(e.delta))}, kit ${money(e.price)}${e.band === "within" ? "" : e.band === "above" ? ", above the band" : ", below the band"})`;
  };
  if (!kit.slots.length) return null;
  return (
    <section className="space-y-3">
      {kit.rooms.map((room) => (
        <div key={room}>
          <div className="text-sm font-semibold mb-1">{room}</div>
          <ul className="grid sm:grid-cols-2 gap-2">
            {kit.slots.filter((s) => s.room === room).map((s) => {
              const sku = sel[s.id] || s.default_sku;
              const p = kit.products?.[sku] || {};
              const out = exclude.includes(s.id);
              const choices = [s.default_sku, ...(s.options || [])];
              return (
                <li key={s.id} className={`rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-2 flex gap-2 ${out ? "opacity-50" : ""}`}>
                  <span className="w-20 shrink-0"><ProductImage src={p.thumb} alt={p.name} ratio="1 / 1" /></span>
                  <div className="text-xs space-y-1 min-w-0 flex-1">
                    <div className="font-semibold text-sm">{s.label} <span className="font-normal text-[var(--color-text-muted)]">× {s.qty}</span></div>
                    {choices.length > 1 ? (
                      <div className="space-y-1">
                        <div className="flex flex-wrap gap-1" role="radiogroup" aria-label={`Product for ${s.label}`}>
                          {choices.map((c) => (
                            <button key={c} type="button" role="radio" aria-checked={sku === c} disabled={out} title={optionText(s.id, c)}
                                    aria-label={optionText(s.id, c)} onClick={() => setSel({ ...sel, [s.id]: c })}
                                    className={`w-11 rounded border-2 ${sku === c ? "border-[var(--color-primary)]" : "border-transparent opacity-80"}`}>
                              <ProductImage src={kit.products?.[c]?.thumb} alt="" ratio="1 / 1" />
                            </button>
                          ))}
                        </div>
                        <div>{optionText(s.id, sku)}</div>
                      </div>
                    ) : <div>{p.name || sku}</div>}
                    {p.dimensions && <div className="text-[var(--color-text-muted)]">{p.dimensions}</div>}
                    {!kit.products?.[sku] && <div className="text-[var(--color-danger)]">Not in the catalogue</div>}
                    {rows[s.id] && <div>{money(rows[s.id].amount)}</div>}
                    {s.optional && (
                      <label className="inline-flex items-center gap-1">
                        <input type="checkbox" checked={!out} onChange={(e) => setExclude(e.target.checked ? exclude.filter((x) => x !== s.id) : [...exclude, s.id])} /> Include
                      </label>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </section>
  );
}

const FLOOR_TEXT = {
  ok: ["Above the lowest margin", "text-emerald-700"],
  below: ["Below the lowest margin", "text-[var(--color-danger)]"],
  not_set: ["The lowest margin isn't set yet (an administrator sets it under Kit margin rules on the kits page)", "text-[var(--color-text-muted)]"],
  incomplete: ["Some pieces have no landing cost, so the margin is incomplete", "text-amber-700"],
};
const BAND_TEXT = { within: "Inside the target band", below: "Below the target band", above: "Above the target band" };

function PriceCard({ card }) {
  const m = card.margin;
  const line = (label, value, strong = false) => (
    <div className="flex justify-between gap-2"><span className="text-[var(--color-text-muted)]">{label}</span><span className={strong ? "font-semibold" : ""}>{value}</span></div>
  );
  return (
    <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-sm space-y-1" data-testid="kit-price-card">
      <div className="font-semibold">Price</div>
      {line(`${card.pieces} pieces at catalogue prices`, money(card.list_total))}
      {card.discount > 0 && line(`Kit discount ${card.discount_pct}%`, `− ${money(card.discount)}`)}
      {line("Kit price before GST", money(card.price), true)}
      <div className="text-xs">{BAND_TEXT[card.band.status]} ({money(card.band.min)} to {money(card.band.max)})</div>
      {card.unpriced?.length > 0 && <div className="text-xs text-amber-700">No catalogue price: {card.unpriced.join(", ")}</div>}
      {card.missing?.length > 0 && <div className="text-xs text-[var(--color-danger)]">Not in the catalogue: {card.missing.join(", ")}</div>}
      {m && (
        <div className="pt-2 mt-2 border-t border-[var(--color-border)] space-y-1">
          <div className="font-semibold">Margin <span className="text-xs font-normal text-[var(--color-text-muted)]">(landing-price holders only)</span></div>
          {line("Landing cost", money(m.cost))}
          {line(`Gross margin (${m.gross_pct}%)`, money(m.gross))}
          {m.oc_pct > 0 && line(`Architect commission ${m.oc_pct}%`, `− ${money(m.oc)}`)}
          {m.delivery_pct > 0 && line(`Delivery and fitting ${m.delivery_pct}%`, `− ${money(m.delivery)}`)}
          {line(`Net margin (${m.net_pct}%)`, money(m.net), true)}
          <div className={`text-xs ${FLOOR_TEXT[m.status][1]}`}>
            {FLOOR_TEXT[m.status][0]}{m.floor_pct != null && m.status !== "not_set" ? ` of ${m.floor_pct}%` : ""}
          </div>
          {m.no_cost?.length > 0 && <div className="text-xs text-amber-700">No landing cost: {m.no_cost.join(", ")}</div>}
        </div>
      )}
      <div className="text-[11px] text-[var(--color-text-muted)] pt-1">{card.gst_note}</div>
    </section>
  );
}

/** Kit (with the swaps and optional pieces chosen above) to a draft Furniture quotation, grouped by room. */
function QuotePanel({ kitId, sel, exclude }) {
  const [customer, setCustomer] = useState({ id: "", project: "", name: "" });
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const rid = useRef(requestId());
  useEffect(() => { rid.current = requestId(); setDone(null); }, [kitId, sel, exclude, customer]);
  const ready = Boolean(customer.id || customer.name);
  const make = async () => {
    if (busy || !ready) return;
    setBusy(true);
    try {
      const body = { selections: sel, exclude, client_request_id: rid.current };
      if (customer.id) Object.assign(body, { customer_id: customer.id, project_id: customer.project || "" });
      else body.customer_name = customer.name;
      const { data } = await api.post(`/studio/kits/${kitId}/request-quotation`, body);
      setDone(data);
      toast.success(data.created ? "Draft quotation made" : "This quotation was already made");
    } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };
  return (
    <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-2 text-sm" data-testid="kit-quote">
      <div className="font-semibold">Make a draft quotation</div>
      <CustomerProjectPicker customerId={customer.id} projectId={customer.project} compact
                             onChange={({ customer: c, project }) => setCustomer({ id: c?.id || "", project: project?.id || "", name: "" })} />
      {!customer.id && <NameOnlyCustomer value={customer.name} testid="kit-name-only" onSave={(n) => setCustomer({ id: "", project: "", name: n })} />}
      <button type="button" disabled={busy || !ready} onClick={make} className={`${primary} w-full justify-center`}>
        {busy ? "Making…" : "Make draft quotation"}
      </button>
      {done && (
        <div className="text-xs">
          Quotation {done.quote.quote_no} is a draft.{" "}
          <Link to={`/quotes/ws/${done.quote.id}`} className="underline font-medium">Open it</Link>
          {(done.quote.reasons || []).map((r) => <div key={r} className="text-amber-700">{r}</div>)}
        </div>
      )}
    </section>
  );
}
