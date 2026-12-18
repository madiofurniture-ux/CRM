import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { ArrowLeftRight, Check, ChevronLeft, ChevronRight, Expand, Minus, Plus, Search, Star, Trash2, Upload, X } from "lucide-react";
import api from "@/lib/api";
import { newRequestId } from "@/lib/requestId";
import Topbar from "@/components/Topbar";
import ErrorState from "@/components/ErrorState";
import Dialog from "@/components/ui/Dialog";
import ProductImage from "@/components/studio/ProductImage";
import { errText, isConflict, money } from "@/components/studio/studioUtils";

/** /architect-studio/kits/:id/board: the combo board. A draft combo shown as pictures, room by room. Tap a piece to
 * change it, add pieces and swap choices from a picture catalogue (filtered by kind of piece, collection and price),
 * and watch the combo's price, band and margin move as you go. Every change is saved as you make it (guarded by the
 * kit's revision). Landing-price holders only, like every kit change. docs/STUDIO_KITS.md, "Combo board". */

const ROOMS = ["Living room", "Dining", "Master bedroom", "Bedroom 2", "Bedroom 3", "Kids' bedroom", "Study", "Balcony"];
const FLAT_TYPES = ["1BHK", "2BHK", "3BHK", "4BHK", "Villa"];
const KINDS = [["", "All"], ["sofa", "Sofas"], ["recliner", "Recliners"], ["bed", "Beds"], ["dining", "Dining sets"],
  ["accent_chair", "Accent chairs"], ["other", "Other"]];
const KIND_LABEL = { sofa: "Sofa", recliner: "Recliner sofa", bed: "Bed", dining: "Dining set", accent_chair: "Accent chair", other: "Piece" };
const MAX_OPTIONS = 8;
const MAX_SLOTS = 30;
const field = "min-h-[40px] px-3 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm text-[var(--color-text)]";
const btn = "min-h-[40px] px-3 inline-flex items-center justify-center gap-1 rounded border border-[var(--color-border)] text-sm disabled:opacity-50";
const primary = "min-h-[40px] px-3 inline-flex items-center justify-center gap-1 rounded bg-[var(--color-primary)] text-white text-sm font-semibold disabled:opacity-50";

// HD pictures (the product's own stored pictures, up to 1000 px) are fetched once per product and kept for the visit.
const hdCache = new Map();
function useProductDetail(sku) {
  const [d, setD] = useState(() => (sku && hdCache.get(sku)) || null);
  useEffect(() => {
    if (!sku) { setD(null); return undefined; }
    if (hdCache.has(sku)) { setD(hdCache.get(sku)); return undefined; }
    let live = true;
    setD(null);
    api.get(`/studio/products/${encodeURIComponent(sku)}`)
      .then(({ data }) => { hdCache.set(sku, data); if (live) setD(data); })
      .catch(() => { hdCache.set(sku, { images: [] }); if (live) setD({ images: [] }); });
    return () => { live = false; };
  }, [sku]);
  return d;
}

function HdPicture({ sku, thumb, alt, ratio = "4 / 3", onOpen }) {
  const d = useProductDetail(sku);
  const src = d?.images?.[0] || thumb;
  return (
    <button type="button" onClick={onOpen} aria-label={`View ${alt || "picture"} large`} className="block w-full relative group">
      <ProductImage src={src} alt={alt} ratio={ratio} contain eager />
      <span className="absolute top-2 right-2 rounded-full bg-black/50 text-white p-1.5 opacity-80 group-hover:opacity-100"><Expand size={14} /></span>
    </button>
  );
}

const slotId = () => newRequestId();

export default function ComboBoard() {
  const { id } = useParams();
  const nav = useNavigate();
  const [kit, setKit] = useState(null);
  const [err, setErr] = useState("");
  const [slots, setSlots] = useState([]);
  const [info, setInfo] = useState({ name: "", flat_type: "" });
  const [extra, setExtra] = useState({});            // products picked on this visit, before the server knows them
  const [saving, setSaving] = useState("saved");     // saved | waiting | saving | error
  const [browse, setBrowse] = useState(null);        // {mode: replace|add|option, index, room}
  const [view, setView] = useState(null);            // {sku, name, thumb, actions}
  const rev = useRef(0);
  const pending = useRef(null);
  const timer = useRef(null);
  const inFlight = useRef(false);

  const adopt = useCallback((k, keepLocal = false) => {
    setKit(k);
    rev.current = k.revision;
    if (!keepLocal) {
      setSlots(k.slots.map((s) => ({ ...s, options: [...(s.options || [])] })));
      setInfo({ name: k.name || "", flat_type: k.flat_type || "" });
    }
  }, []);
  const load = useCallback(() => {
    setErr("");
    api.get(`/studio/kits/${id}`, { skipCache: true }).then(({ data }) => adopt(data)).catch((e) => setErr(errText(e, "Couldn't open this combo.")));
  }, [id, adopt]);
  useEffect(load, [load]);

  // Save as you go: the newest state waits ~0.7 s, then goes with the revision it was built on. A change made while a
  // save is on its way is sent right after it, with the new revision.
  const flush = useCallback(async () => {
    if (inFlight.current || !pending.current) return;
    const body = pending.current;
    pending.current = null;
    inFlight.current = true;
    setSaving("saving");
    try {
      const { data } = await api.put(`/studio/kits/${id}`, { ...body, expected_revision: rev.current });
      adopt(data, true);
      setSaving(pending.current ? "waiting" : "saved");
    } catch (e) {
      setSaving("error");
      toast.error(errText(e, "Couldn't save that change."));
      if (isConflict(e)) { pending.current = null; load(); }
    } finally {
      inFlight.current = false;
      if (pending.current) flush();
    }
  }, [id, adopt, load]);

  const queue = useCallback((nextSlots, nextInfo) => {
    pending.current = {
      name: (nextInfo.name || "").trim() || "Untitled combo", flat_type: nextInfo.flat_type || "",
      slots: nextSlots.map(({ id: sid, label, room, qty, optional, default_sku: d, options, note }) => ({
        id: sid, label, room, qty: Number(qty) || 1, optional: Boolean(optional), default_sku: d, options: options || [], note: note || "",
      })),
    };
    setSaving("waiting");
    clearTimeout(timer.current);
    timer.current = setTimeout(flush, 700);
  }, [flush]);
  // Leaving the board sends what is still waiting rather than dropping it.
  useEffect(() => () => { clearTimeout(timer.current); if (pending.current) flush(); }, [flush]);

  const change = (nextSlots, nextInfo = info) => { setSlots(nextSlots); setInfo(nextInfo); queue(nextSlots, nextInfo); };
  const setSlot = (i, patch) => change(slots.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const remember = (p) => setExtra((x) => ({ ...x, [p.sku]: { sku: p.sku, name: p.name, thumb: p.thumb, mrp: p.price, dimensions: p.dimensions } }));
  const products = useMemo(() => ({ ...extra, ...(kit?.products || {}) }), [extra, kit]);

  const pick = (p, as) => {
    if (!browse) return;
    remember(p);
    const { mode, index, room } = browse;
    if (mode === "add") {
      if (slots.length >= MAX_SLOTS) { toast.error(`A combo holds at most ${MAX_SLOTS} pieces.`); return; }
      change([...slots, { id: slotId(), label: KIND_LABEL[p.kind] && p.kind !== "other" ? KIND_LABEL[p.kind] : p.name, room: room || "Living room",
        qty: 1, optional: false, default_sku: p.sku, options: [], note: "" }]);
      toast.success(`Added ${p.name}`);
      setBrowse(null);
      return;
    }
    const s = slots[index];
    if (!s) return;
    if (as === "option" || mode === "option") {
      if (p.sku === s.default_sku || s.options.includes(p.sku)) { toast.info("Already in this piece."); return; }
      if (s.options.length >= MAX_OPTIONS) { toast.error(`A piece takes at most ${MAX_OPTIONS} swap choices.`); return; }
      setSlot(index, { options: [...s.options, p.sku] });
      toast.success(`${p.name} added as a swap choice`);
      return;                                         // stay open: several choices are often added in a row
    }
    setSlot(index, { default_sku: p.sku, options: s.options.filter((o) => o !== p.sku) });
    toast.success(`${s.label} is now ${p.name}`);
    setBrowse(null);
  };

  if (err) return <><Topbar title="Combo board" /><div className="p-4 sm:p-6"><ErrorState title="Couldn't open this combo" hint={err} onRetry={load} /></div></>;
  if (!kit) return <><Topbar title="Combo board" /><div className="p-4 sm:p-6"><div className="h-64 rounded bg-black/5 animate-pulse" aria-busy="true" /></div></>;
  if (!kit.can_manage || kit.status !== "Draft") {
    return (
      <><Topbar title="Combo board" /><div className="p-4 sm:p-6 space-y-3">
        <p className="text-sm">{kit.status !== "Draft" ? "A published or retired combo is locked so its quotations always match it. Make a new version on the kit page to change it." : "Only people who build kits can change combos."}</p>
        <Link to={`/architect-studio/kits/${id}`} className={btn}>Open the kit page</Link>
      </div></>
    );
  }

  const card = kit.card;
  const rooms = [...ROOMS.filter((r) => slots.some((s) => s.room === r)), ...[...new Set(slots.map((s) => s.room))].filter((r) => !ROOMS.includes(r))];
  const autoLive = kit.combo?.auto && kit.revision === kit.combo?.auto_revision;
  const target = browse && browse.mode !== "add" ? slots[browse.index] : null;

  return (
    <>
      <Topbar title="Combo board" subtitle={`${kit.code} · version ${kit.version} · Draft`} />
      <div className="pb-28">
        <BoardBar kit={kit} card={card} info={info} saving={saving} slots={slots}
                  onInfo={(next) => change(slots, next)} onDone={() => nav(`/architect-studio/kits/${id}`)} />
        <div className="p-4 sm:p-6 space-y-5">
          {autoLive && (
            <p className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-xs text-sky-900">
              The CRM builds this combo by itself from the catalogue. Once you change it here, it is yours and stops rebuilding.
            </p>
          )}
          {(kit.combo?.gaps?.length > 0 || kit.combo?.notes?.length > 0) && (
            <details className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
              <summary className="cursor-pointer font-semibold text-sm">Notes from when the combo was filled</summary>
              <div className="mt-1 space-y-1">{[...(kit.combo.gaps || []), ...(kit.combo.notes || [])].map((g) => <div key={g}>{g}</div>)}</div>
            </details>
          )}
          {slots.length === 0 && (
            <div className="rounded-lg border-2 border-dashed border-[var(--color-border)] p-8 text-center space-y-3">
              <p className="text-sm">Start with the living room: pick the sofa from the pictures, then add the rest room by room.</p>
              <button type="button" className={primary} onClick={() => setBrowse({ mode: "add", room: "Living room" })}><Plus size={14} /> Add the first piece</button>
            </div>
          )}
          {rooms.map((room) => (
            <section key={room} aria-label={room}>
              <div className="flex items-center justify-between gap-2 mb-2">
                <h2 className="font-heading font-semibold text-[var(--color-navy)]">{room}</h2>
                <button type="button" className={btn} onClick={() => setBrowse({ mode: "add", room })}><Plus size={14} /> Add to {room.toLowerCase()}</button>
              </div>
              <ul className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3">
                {slots.map((s, i) => (s.room !== room ? null : (
                  <PieceCard key={s.id} s={s} products={products} row={card?.rows?.find((r) => r.slot_id === s.id)}
                             onChange={(patch) => setSlot(i, patch)} onRemove={() => change(slots.filter((_, j) => j !== i))}
                             onBrowse={(mode) => setBrowse({ mode, index: i, room: s.room })}
                             onView={(sku) => setView({ sku, name: products[sku]?.name || sku, thumb: products[sku]?.thumb, price: products[sku]?.mrp })} />
                )))}
              </ul>
            </section>
          ))}
          {slots.length > 0 && (
            <AddRoom used={rooms} onAdd={(room) => setBrowse({ mode: "add", room })} />
          )}
        </div>
      </div>
      {browse && (
        <Browser target={target} mode={browse.mode} room={browse.room} products={products}
                 onClose={() => setBrowse(null)} onPick={pick} onView={(p) => setView({ sku: p.sku, name: p.name, thumb: p.thumb, product: p })} />
      )}
      {view && (
        <Viewer view={view} onClose={() => setView(null)}
                actions={browse && view.product ? (
                  <>
                    {browse.mode !== "add" && browse.mode !== "option" && (
                      <button type="button" className={btn} onClick={() => { pick(view.product, "option"); setView(null); }}><ArrowLeftRight size={14} /> Add as swap choice</button>
                    )}
                    <button type="button" className={primary} onClick={() => { pick(view.product); setView(null); }}>
                      <Check size={14} /> {browse.mode === "add" ? `Add to ${(browse.room || "").toLowerCase()}` : browse.mode === "option" ? "Add as swap choice" : "Use this"}
                    </button>
                  </>
                ) : null} />
      )}
    </>
  );
}

/** Sticky top bar: name, flat type, the price against its band, the margin (landing-price holders) and save state. */
function BoardBar({ kit, card, info, saving, slots, onInfo, onDone }) {
  const band = card?.band;
  const price = card?.price;
  const pct = band && band.max > 0 && price != null ? Math.min(100, Math.max(0, (price / (band.max * 1.2)) * 100)) : null;
  const lo = band && band.max > 0 ? (band.min / (band.max * 1.2)) * 100 : 0;
  const hi = band && band.max > 0 ? (band.max / (band.max * 1.2)) * 100 : 0;
  const tone = band?.status === "within" ? "bg-emerald-500" : band?.status === "above" ? "bg-amber-500" : "bg-sky-500";
  const m = card?.margin;
  const SAVE = { saved: "All changes saved", waiting: "Saving…", saving: "Saving…", error: "Not saved: check the message" };
  return (
    <div className="sticky top-0 z-30 border-b border-[var(--color-border)] bg-[var(--color-surface)]/95 backdrop-blur px-4 sm:px-6 py-3 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <input value={info.name} maxLength={120} aria-label="Combo name" onChange={(e) => onInfo({ ...info, name: e.target.value })}
               className={`${field} flex-1 min-w-[180px] font-semibold`} />
        <select aria-label="Flat type" value={info.flat_type} onChange={(e) => onInfo({ ...info, flat_type: e.target.value })} className={field}>
          <option value="">Any flat</option>{FLAT_TYPES.map((x) => <option key={x}>{x}</option>)}
        </select>
        <span className={`text-xs ${saving === "error" ? "text-[var(--color-danger)]" : "text-[var(--color-text-muted)]"}`} role="status">{SAVE[saving]}</span>
        <button type="button" onClick={onDone} className={primary} disabled={saving === "waiting" || saving === "saving"}>Done</button>
      </div>
      {price != null && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          <span><span className="font-semibold text-base">{money(price)}</span> <span className="text-xs text-[var(--color-text-muted)]">before GST · {card.pieces} pieces in {slots.length} slots</span></span>
          {pct != null && (
            <div className="flex-1 min-w-[180px] max-w-md" aria-label={`Target band ${money(band.min)} to ${money(band.max)}`}>
              <div className="relative h-2 rounded-full bg-black/10">
                <div className="absolute h-2 rounded-full bg-emerald-200" style={{ left: `${lo}%`, width: `${Math.max(1, hi - lo)}%` }} />
                <div className={`absolute h-2 rounded-full ${tone}`} style={{ width: `${pct}%`, opacity: 0.85 }} />
              </div>
              <div className="flex justify-between text-[10px] text-[var(--color-text-muted)] mt-0.5">
                <span>Band {money(band.min)} to {money(band.max)}</span>
                <span>{band.status === "within" ? "In the band" : band.status === "above" ? `${money(price - band.max)} above` : `${money(band.min - price)} below`}</span>
              </div>
            </div>
          )}
          {m && (
            <span className={`text-xs ${m.status === "below" ? "text-[var(--color-danger)]" : "text-[var(--color-text-muted)]"}`}>
              Net margin {m.net_pct}%{m.floor_pct != null ? ` (lowest ${m.floor_pct}%)` : ""}{m.no_cost?.length ? ", some pieces have no landing cost" : ""}
            </span>
          )}
        </div>
      )}
      <Link to={`/architect-studio/kits/${kit.id}`} className="text-xs text-[var(--color-primary)]">Kit page (PDF, publish, quotation)</Link>
    </div>
  );
}

function PieceCard({ s, products, row, onChange, onRemove, onBrowse, onView }) {
  const p = products[s.default_sku] || {};
  const unit = row?.unit_price ?? p.mrp;
  return (
    <li className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] overflow-hidden flex flex-col" data-testid="board-piece">
      <HdPicture sku={s.default_sku} thumb={p.thumb} alt={p.name || s.label} onOpen={() => onView(s.default_sku)} />
      <div className="p-3 space-y-2 flex-1 flex flex-col">
        <input value={s.label} maxLength={60} aria-label="Piece name" onChange={(e) => onChange({ label: e.target.value })}
               className="w-full font-semibold text-sm bg-transparent border-b border-transparent hover:border-[var(--color-border)] focus:border-[var(--color-primary)] outline-none" />
        <div className="text-xs text-[var(--color-text-muted)]">{p.name || s.default_sku}{p.dimensions ? ` · ${p.dimensions}` : ""}</div>
        {!products[s.default_sku] && <div className="text-xs text-[var(--color-danger)]">Not in the catalogue any more: change it</div>}
        <div className="flex items-center gap-2 text-sm">
          {unit != null && <span>{money(unit)}{s.qty > 1 ? ` × ${s.qty} = ${money(unit * s.qty)}` : ""}</span>}
          <span className="ml-auto inline-flex items-center rounded border border-[var(--color-border)]">
            <button type="button" aria-label="One less" disabled={s.qty <= 1} onClick={() => onChange({ qty: s.qty - 1 })} className="min-h-[36px] px-2 disabled:opacity-40"><Minus size={14} /></button>
            <span className="px-2 text-sm" aria-label="Quantity">{s.qty}</span>
            <button type="button" aria-label="One more" disabled={s.qty >= 20} onClick={() => onChange({ qty: s.qty + 1 })} className="min-h-[36px] px-2 disabled:opacity-40"><Plus size={14} /></button>
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="inline-flex items-center gap-1 min-h-[32px]">
            <input type="checkbox" checked={Boolean(s.optional)} onChange={(e) => onChange({ optional: e.target.checked })} /> Optional
          </label>
          <select aria-label="Room" value={s.room} onChange={(e) => onChange({ room: e.target.value })} className="min-h-[32px] px-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-xs">
            {[...new Set([...ROOMS, s.room])].map((r) => <option key={r}>{r}</option>)}
          </select>
        </div>
        <div>
          <div className="text-[11px] text-[var(--color-text-muted)] mb-1">Swap choices ({s.options.length} of {MAX_OPTIONS})</div>
          <div className="flex flex-wrap gap-1.5">
            {s.options.map((o) => (
              <div key={o} className="relative w-14">
                <button type="button" onClick={() => onView(o)} title={products[o]?.name || o} className="block w-14">
                  <ProductImage src={products[o]?.thumb} alt={products[o]?.name || o} ratio="1 / 1" />
                </button>
                <button type="button" aria-label={`Make ${products[o]?.name || o} the main pick`} title="Make this the main pick"
                        onClick={() => onChange({ default_sku: o, options: [s.default_sku, ...s.options.filter((x) => x !== o)].slice(0, MAX_OPTIONS) })}
                        className="absolute bottom-0 left-0 rounded-tr bg-black/55 text-white p-0.5"><Star size={11} /></button>
                <button type="button" aria-label={`Remove swap choice ${products[o]?.name || o}`}
                        onClick={() => onChange({ options: s.options.filter((x) => x !== o) })}
                        className="absolute top-0 right-0 rounded-bl bg-black/55 text-white p-0.5"><X size={11} /></button>
              </div>
            ))}
            {s.options.length < MAX_OPTIONS && (
              <button type="button" onClick={() => onBrowse("option")} aria-label="Add swap choices"
                      className="w-14 aspect-square rounded border-2 border-dashed border-[var(--color-border)] flex items-center justify-center text-[var(--color-text-muted)]"><Plus size={16} /></button>
            )}
          </div>
        </div>
        <div className="flex gap-2 pt-1 mt-auto">
          <button type="button" onClick={() => onBrowse("replace")} className={`${primary} flex-1`}><ArrowLeftRight size={14} /> Change</button>
          <button type="button" onClick={onRemove} aria-label={`Remove ${s.label}`} className={`${btn} text-[var(--color-danger)]`}><Trash2 size={14} /></button>
        </div>
      </div>
    </li>
  );
}

function AddRoom({ used, onAdd }) {
  const free = ROOMS.filter((r) => !used.includes(r));
  const [room, setRoom] = useState("");
  if (!free.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-dashed border-[var(--color-border)] p-3">
      <span className="text-sm">Add a room</span>
      <select aria-label="Room to add" value={room} onChange={(e) => setRoom(e.target.value)} className={field}>
        <option value="">Choose a room</option>{free.map((r) => <option key={r}>{r}</option>)}
      </select>
      <button type="button" disabled={!room} onClick={() => { onAdd(room); setRoom(""); }} className={btn}><Plus size={14} /> Pick its first piece</button>
    </div>
  );
}

/** The picture catalogue: furniture from the Virtual Catalogue and stock, by kind, collection and price. */
function Browser({ target, mode, room, products, onClose, onPick, onView }) {
  const like = mode === "replace" ? target?.default_sku : mode === "option" ? target?.default_sku : "";
  const current = like ? products[like] : null;
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const [kind, setKind] = useState(like ? null : ""); // null until the first answer says what the piece being changed is
  const [collection, setCollection] = useState("");
  const [sort, setSort] = useState("near");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { const t = setTimeout(() => { setTerm(q.trim()); setPage(1); }, 300); return () => clearTimeout(t); }, [q]);
  useEffect(() => {
    let live = true;
    setBusy(true);
    const params = new URLSearchParams({ q: term, collection, page: String(page), page_size: "24" });
    if (kind) params.set("kind", kind);
    if (like && kind === null) params.set("like", like);
    if (sort === "near" && current?.mrp) params.set("near", String(current.mrp));
    if (sort === "price" || sort === "-price") params.set("sort", sort);
    api.get(`/studio/kits/browse?${params.toString()}`, { skipCache: true })
      .then(({ data: d }) => {
        if (!live) return;
        if (kind === null) { setKind(d.preset?.kind || ""); if (d.preset?.kind) return; }  // ask again, filtered to that kind
        setData(d);
      })
      .catch((e) => { if (live) { toast.error(errText(e)); setData({ items: [], total: 0, kinds: {}, collections: [] }); } })
      .finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, [term, kind, collection, sort, page, like, current?.mrp]);

  const title = mode === "add" ? `Add a piece to ${(room || "").toLowerCase()}` : mode === "option" ? `Swap choices for ${target?.label || "this piece"}` : `Change ${target?.label || "this piece"}`;
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const action = mode === "add" ? "Add" : mode === "option" ? "Add as choice" : "Use this";
  return (
    <Dialog title={title} onClose={onClose} size="xl" drawer>
      <div className="space-y-3">
        {current && (
          <div className="flex items-center gap-2 text-xs rounded border border-[var(--color-border)] p-2">
            <span className="w-12 shrink-0"><ProductImage src={current.thumb} alt={current.name} ratio="1 / 1" /></span>
            <span>Now: <b>{current.name}</b>{current.mrp != null ? ` · ${money(current.mrp)}` : ""}</span>
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          <label className="relative flex-1 min-w-[180px]">
            <Search size={14} className="absolute left-2.5 top-3 text-[var(--color-text-muted)]" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, code or size" aria-label="Search the catalogue" className={`${field} w-full pl-8`} />
          </label>
          <select aria-label="Collection" value={collection} onChange={(e) => { setCollection(e.target.value); setPage(1); }} className={field}>
            <option value="">All collections</option>
            {(data?.collections || []).map((c) => <option key={c.id} value={c.id}>{c.label} ({c.products})</option>)}
            <option value="stock">Stock</option>
          </select>
          <select aria-label="Order" value={sort} onChange={(e) => { setSort(e.target.value); setPage(1); }} className={field}>
            {current?.mrp ? <option value="near">Nearest in price</option> : <option value="near">By name</option>}
            <option value="price">Price, low to high</option>
            <option value="-price">Price, high to low</option>
          </select>
        </div>
        <div className="flex flex-wrap gap-1" role="group" aria-label="Kind of piece">
          {KINDS.map(([k, label]) => (
            <button key={k || "all"} type="button" aria-pressed={kind === k} onClick={() => { setKind(k); setPage(1); }}
                    className={`min-h-[34px] px-3 rounded-full border text-xs ${kind === k ? "bg-[var(--color-primary)] text-white border-transparent" : "border-[var(--color-border)]"}`}>
              {label}{data?.kinds && k ? ` ${data.kinds[k] || 0}` : ""}
            </button>
          ))}
        </div>
        {!data ? <div className="h-48 rounded bg-black/5 animate-pulse" aria-busy="true" /> : data.items.length === 0 ? (
          <div className="text-sm text-[var(--color-text-muted)] p-4 text-center space-y-2">
            <p>Nothing matches. Try another kind or collection, or load a supplier's brochure.</p>
            <Link to="/virtual-catalogue?import=1" className={btn}><Upload size={14} /> Upload a vendor catalogue</Link>
          </div>
        ) : (
          <ul className={`grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-2 ${busy ? "opacity-60" : ""}`}>
            {data.items.map((p) => {
              const delta = current?.mrp != null && p.price ? p.price - current.mrp : null;
              const taken = target && (p.sku === target.default_sku || target.options?.includes(p.sku));
              return (
                <li key={p.sku} className="rounded-lg border border-[var(--color-border)] overflow-hidden flex flex-col bg-[var(--color-surface)]">
                  <button type="button" onClick={() => onView(p)} className="relative block" aria-label={`View ${p.name} large`}>
                    <ProductImage src={p.thumb} alt={p.name} ratio="1 / 1" contain />
                    {p.collection_label && <span className="absolute top-1 left-1 text-[10px] px-1.5 py-0.5 rounded-full bg-black/55 text-white">{p.collection_label}</span>}
                    <span className="absolute top-1 right-1 rounded-full bg-black/45 text-white p-1"><Expand size={12} /></span>
                  </button>
                  <div className="p-2 text-xs space-y-1 flex-1 flex flex-col">
                    <div className="font-semibold line-clamp-2">{p.name}</div>
                    {p.dimensions && <div className="text-[var(--color-text-muted)] line-clamp-1">{p.dimensions}</div>}
                    <div className="flex items-center gap-1">
                      <span className="font-semibold">{p.price ? money(p.price) : "No price"}</span>
                      {delta != null && delta !== 0 && (
                        <span className={delta > 0 ? "text-amber-700" : "text-emerald-700"}>{delta > 0 ? "+" : "−"}{money(Math.abs(delta))}</span>
                      )}
                    </div>
                    <button type="button" disabled={Boolean(taken)} onClick={() => onPick(p)} className={`${primary} mt-auto w-full text-xs`}>
                      {taken ? "Already in" : action}
                    </button>
                    {mode === "replace" && !taken && (
                      <button type="button" onClick={() => onPick(p, "option")} className={`${btn} w-full text-xs`}>As swap choice</button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        {data && pages > 1 && (
          <div className="flex items-center justify-center gap-2 text-sm">
            <button type="button" className={btn} disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page"><ChevronLeft size={14} /></button>
            <span>Page {page} of {pages} · {data.total} products</span>
            <button type="button" className={btn} disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label="Next page"><ChevronRight size={14} /></button>
          </div>
        )}
      </div>
    </Dialog>
  );
}

/** One product large: every stored picture at full size (HD), its size and price. */
function Viewer({ view, onClose, actions }) {
  const d = useProductDetail(view.sku);
  const [n, setN] = useState(0);
  const images = d?.images?.length ? d.images : view.thumb ? [view.thumb] : [];
  const src = images[Math.min(n, Math.max(0, images.length - 1))];
  return (
    <Dialog title={view.name} onClose={onClose} size="xl" footer={actions}>
      <div className="space-y-3">
        <div className="relative">
          <ProductImage src={src} alt={view.name} ratio="4 / 3" contain eager />
          {images.length > 1 && (
            <>
              <button type="button" aria-label="Previous picture" onClick={() => setN((n - 1 + images.length) % images.length)}
                      className="absolute left-2 top-1/2 -translate-y-1/2 rounded-full bg-black/50 text-white p-2"><ChevronLeft size={18} /></button>
              <button type="button" aria-label="Next picture" onClick={() => setN((n + 1) % images.length)}
                      className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full bg-black/50 text-white p-2"><ChevronRight size={18} /></button>
            </>
          )}
          {!d && <div className="absolute bottom-2 left-2 text-[11px] px-2 py-0.5 rounded-full bg-black/55 text-white">Loading the full picture…</div>}
        </div>
        {images.length > 1 && (
          <div className="flex gap-1.5 overflow-x-auto">
            {images.map((im, i) => (
              <button key={i} type="button" onClick={() => setN(i)} aria-pressed={i === n} aria-label={`Picture ${i + 1}`}
                      className={`w-16 shrink-0 rounded border-2 ${i === n ? "border-[var(--color-primary)]" : "border-transparent"}`}>
                <ProductImage src={im} alt="" ratio="1 / 1" />
              </button>
            ))}
          </div>
        )}
        <div className="text-sm space-y-1">
          <div className="text-xs font-mono text-[var(--color-text-muted)]">{view.sku}</div>
          {d?.dimensions && <div>{d.dimensions}</div>}
          {(d?.price ?? view.product?.price ?? view.price) ? <div className="font-semibold">{money(d?.price ?? view.product?.price ?? view.price)} <span className="text-xs font-normal text-[var(--color-text-muted)]">before GST</span></div> : null}
          {Array.isArray(d?.features) && d.features.length > 0 && (
            <ul className="list-disc pl-5 text-xs text-[var(--color-text-muted)]">{d.features.slice(0, 8).map((f) => <li key={f}>{f}</li>)}</ul>
          )}
        </div>
      </div>
    </Dialog>
  );
}
