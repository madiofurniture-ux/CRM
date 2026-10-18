import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Search, X, Package, Plus, Minus, Trash2, ShoppingBag, ScanLine, FileText, Share2, Download,
         MessageCircle, Footprints, Check } from "lucide-react";
import api from "@/lib/api";
import { inrFull, todayIST } from "@/lib/format";
import { downloadPdf } from "@/lib/pdf";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import { StockBadge, rateFromMrp } from "@/components/ProductPicker";
import { waHref } from "@/components/products/productText";

const PAGE = 30;
const ROOMS = ["Living Room", "Dining", "Master Bedroom", "Bedroom 2", "Kids Room", "Study", "Outdoor"];
const draftKey = (uid) => `store-walk:${uid || "me"}`;
const chip = (on) => `shrink-0 text-sm px-3 py-1.5 rounded-full border whitespace-nowrap ${on
  ? "bg-[var(--color-primary,#2563eb)] text-white border-transparent" : "bg-white border-[var(--color-border,#e5e7eb)]"}`;

/** MRP-basis price for a quantity: the best price break the quantity reaches, else the MRP (GST included). */
function unitMrp(item, qty) {
  const tiers = (item.price_tiers || []).filter((t) => qty >= Number(t.min_qty || 0)).sort((a, b) => b.min_qty - a.min_qty);
  return Number(tiers[0]?.price ?? item.mrp) || 0;
}
const loadDraft = (uid) => {
  try { return JSON.parse(localStorage.getItem(draftKey(uid)) || "null") || null; } catch { return null; }
};

/**
 * Store Walk: build a quotation on a phone while walking a customer through the showroom floors. Pick a floor (or
 * search everything, or scan a product's tag), tap products into the current room, and "Make quotation" saves it in
 * one go, priced on the server like any quotation (MRP, price breaks, division GST). The PDF is then ready to share
 * on WhatsApp. The basket is kept on this phone until the quotation is made, so a lost signal or a reload loses nothing.
 */
export default function StoreWalk() {
  const { user } = useAuth();
  const { divisions } = useTenantConfig();
  const saved = useRef(loadDraft(user?.id)).current;
  const [lines, setLines] = useState(saved?.lines || []);          // [{ item, qty, room, rate? }]
  const [room, setRoom] = useState(saved?.room || "");
  const [rooms, setRooms] = useState(saved?.rooms || ROOMS);
  const [cust, setCust] = useState(saved?.cust || { customer_id: "", customer: "", phone: "" });
  const [division, setDivision] = useState(saved?.division || "Furniture");
  const [floor, setFloor] = useState("");
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  const [more, setMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [floors, setFloors] = useState([]);
  const [basket, setBasket] = useState(false);
  const [scan, setScan] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);                           // the quotation just made
  const reqId = useRef(0);
  const canScan = typeof window !== "undefined" && "BarcodeDetector" in window;

  useEffect(() => {
    try { localStorage.setItem(draftKey(user?.id), JSON.stringify({ lines, room, rooms, cust, division })); } catch { /* private mode */ }
  }, [lines, room, rooms, cust, division, user?.id]);
  useEffect(() => {
    api.get("/inventory/lookup/facets").then(({ data }) => setFloors(data?.floors || [])).catch(() => setFloors([]));
  }, []);

  const fetchPage = useCallback((offset) => {
    const id = ++reqId.current;
    const p = new URLSearchParams({ q: q.trim(), limit: String(PAGE), offset: String(offset), thumbs: "true" });
    if (floor) { p.set("floor", floor); p.set("source", "stock"); }
    setLoading(true);
    return api.get(`/inventory/lookup?${p.toString()}`, { skipCache: true })
      .then(({ data }) => {
        if (id !== reqId.current) return;
        const list = Array.isArray(data) ? data : [];
        setRows((prev) => (offset ? [...prev, ...list] : list));
        setMore(list.length === PAGE);
      })
      .catch(() => { if (id === reqId.current && !offset) setRows([]); })
      .finally(() => { if (id === reqId.current) setLoading(false); });
  }, [q, floor]);
  useEffect(() => {
    const t = setTimeout(() => fetchPage(0), 250);
    return () => clearTimeout(t);
  }, [fetchPage]);

  const keyOf = (item, r) => `${item.sku}|${r}`;
  const inBasket = (item) => lines.filter((l) => l.item.sku === item.sku).reduce((a, l) => a + l.qty, 0);
  const add = (item, n = 1) => setLines((ls) => {
    const i = ls.findIndex((l) => keyOf(l.item, l.room) === keyOf(item, room));
    if (i >= 0) return ls.map((l, j) => (j === i ? { ...l, qty: l.qty + n } : l));
    return [...ls, { item, qty: n, room }];
  });
  const setQty = (idx, qty) => setLines((ls) => (qty <= 0 ? ls.filter((_, j) => j !== idx) : ls.map((l, j) => (j === idx ? { ...l, qty } : l))));
  const patch = (idx, p) => setLines((ls) => ls.map((l, j) => (j === idx ? { ...l, ...p } : l)));
  const lineMrp = (l) => (l.rate != null && l.rate !== "" ? Number(l.rate) * (1 + (Number(l.item.gst_pct ?? 18) || 0) / 100)
    : unitMrp(l.item, l.qty)) * l.qty;
  const pcs = lines.reduce((a, l) => a + l.qty, 0);
  const approx = lines.reduce((a, l) => a + lineMrp(l), 0);

  const addRoom = () => {
    const name = (window.prompt("Room or area name") || "").trim().slice(0, 40);
    if (!name) return;
    if (!rooms.includes(name)) setRooms([...rooms, name]);
    setRoom(name);
  };
  const onScan = async (code) => {
    setScan(false);
    const value = String(code || "").trim();
    if (!value) return;
    try {
      let { data } = await api.get(`/inventory/lookup?skus=${encodeURIComponent(value)}`, { skipCache: true });
      if (!data?.length) ({ data } = await api.get(`/inventory/lookup?q=${encodeURIComponent(value)}&limit=2&thumbs=true`, { skipCache: true }));
      if (data?.length === 1) { add(data[0]); toast.success(`Added ${data[0].name}`); }
      else { setQ(value); setFloor(""); toast(data?.length ? "Several products match; pick one" : `No product with code ${value}`); }
    } catch { toast.error("Couldn't look that code up"); }
  };

  const make = async () => {
    if (!lines.length || busy) return;
    if (!cust.customer_id && !cust.customer.trim()) { toast.error("Add the customer's name (or pick them)"); return; }
    if (!cust.customer_id && cust.phone && !/^\+?\d[\d\s-]{8,}$/.test(cust.phone.trim())) { toast.error("Check the phone number"); return; }
    setBusy(true);
    try {
      const { data } = await api.post("/quotes", {
        quote_no: "", date: todayIST(), customer: cust.customer.trim(), customer_id: cust.customer_id,
        phone: cust.phone.trim(), division, stage: "Quoted", mode: "Walk-in", terms: [],
        line_items: lines.map((l) => {
          const typed = l.rate != null && l.rate !== "";
          return { sku: l.item.sku, name: l.item.name, qty: l.qty, group: l.room || "", price_auto: !typed,
                   unit_price: typed ? Number(l.rate) : rateFromMrp(l.item.mrp || 0, l.item.gst_pct ?? 18) };
        }),
      });
      // The server prices the lines after saving; its workspace has the final totals.
      const ws = await api.get(`/quotes/${data.id}/workspace`, { skipCache: true }).then((r) => r.data).catch(() => null);
      setDone({ ...data, ...(ws?.quote || {}), grand_total: ws?.totals?.grand_total ?? ws?.quote?.grand_total ?? data.grand_total });
      setLines([]); setBasket(false);
      try { localStorage.removeItem(draftKey(user?.id)); } catch { /* ignore */ }
    } catch (e) {
      const d = e?.response?.data?.detail;
      toast.error(typeof d === "string" ? d : "Couldn't make the quotation; your basket is kept, try again");
    } finally { setBusy(false); }
  };

  if (done) return <Made quote={done} onNew={() => { setDone(null); setCust({ customer_id: "", customer: "", phone: "" }); setRoom(""); }} />;

  return (
    <div className="max-w-5xl mx-auto px-3 sm:px-6 pb-28" data-testid="store-walk">
      {/* Sticky search + floors + rooms */}
      <div className="sticky top-0 z-20 bg-[var(--color-bg,#f8fafc)] pt-2 pb-2 space-y-2">
        <div className="flex items-center gap-2">
          <h1 className="font-semibold text-lg flex items-center gap-2 mr-auto"><Footprints size={18} /> Store walk</h1>
          <Link to="/quotes" className="text-sm text-[var(--color-text-muted,#6b7280)] hover:underline">All quotations</Link>
        </div>
        <div className="flex gap-2">
          <label className="flex items-center gap-2 flex-1 min-w-0 px-3 py-2.5 rounded-xl border border-[var(--color-border,#e5e7eb)] bg-white focus-within:border-[var(--color-primary,#2563eb)]">
            <Search size={16} className="text-[var(--color-text-muted,#9ca3af)] shrink-0" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, code, colour…" enterKeyHint="search"
                   aria-label="Search products" className="w-full min-w-0 outline-none text-base bg-transparent" data-testid="walk-search" />
            {q && <button type="button" onClick={() => setQ("")} aria-label="Clear search" className="p-0.5"><X size={15} /></button>}
          </label>
          {canScan && (
            <button type="button" onClick={() => setScan(true)} className="px-3 rounded-xl border border-[var(--color-border,#e5e7eb)] bg-white"
                    aria-label="Scan a product tag" data-testid="walk-scan"><ScanLine size={18} /></button>
          )}
        </div>
        {floors.length > 0 && (
          <div className="flex gap-1.5 overflow-x-auto -mx-1 px-1 pb-0.5" aria-label="Floor" role="group">
            {["", ...floors].map((f) => (
              <button key={f || "all"} type="button" onClick={() => setFloor(f)} aria-pressed={floor === f} className={chip(floor === f)}
                      data-testid={`walk-floor-${f || "all"}`}>{f || "All floors"}</button>
            ))}
          </div>
        )}
        <div className="flex gap-1.5 overflow-x-auto -mx-1 px-1 pb-0.5 items-center" aria-label="Room for new items" role="group">
          <span className="text-xs text-[var(--color-text-muted,#6b7280)] shrink-0">Adding to</span>
          {["", ...rooms].map((r) => (
            <button key={r || "none"} type="button" onClick={() => setRoom(r)} aria-pressed={room === r}
                    className={`${chip(room === r)} text-xs py-1`}>{r || "No room"}</button>
          ))}
          <button type="button" onClick={addRoom} className={`${chip(false)} text-xs py-1`} aria-label="Add a room"><Plus size={12} /></button>
        </div>
      </div>

      {/* Products */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2.5 mt-1">
        {rows.map((r) => {
          const n = inBasket(r);
          return (
            <div key={r.sku} className={`rounded-xl border bg-white overflow-hidden flex flex-col ${n ? "ring-2 ring-[var(--color-primary,#2563eb)] border-transparent" : ""}`}
                 data-testid={`walk-card-${r.sku}`}>
              <button type="button" onClick={() => add(r)} className="block text-left flex-1" aria-label={`Add ${r.name}`}>
                <div className="aspect-[4/3] bg-[var(--color-surface-2,#f3f4f6)] flex items-center justify-center relative">
                  {r.thumb ? <img src={r.thumb} alt="" loading="lazy" className="w-full h-full object-cover" />
                    : <Package size={26} className="text-[var(--color-text-muted,#9ca3af)]" aria-hidden="true" />}
                  {n > 0 && <span className="absolute top-1.5 right-1.5 min-w-[22px] h-[22px] px-1 rounded-full bg-[var(--color-primary,#2563eb)] text-white text-xs font-bold grid place-items-center">{n}</span>}
                  {r.location && !floor && <span className="absolute bottom-1.5 left-1.5 text-[10px] px-1.5 py-0.5 rounded bg-black/60 text-white">{r.location}</span>}
                  {r.virtual && <span className="absolute bottom-1.5 left-1.5 text-[10px] px-1.5 py-0.5 rounded bg-black/60 text-white">Made to order</span>}
                </div>
                <div className="p-2">
                  <div className="text-sm font-medium leading-snug line-clamp-2">{r.name}</div>
                  <div className="text-[11px] text-[var(--color-text-muted,#6b7280)] truncate"><span className="font-mono">{r.sku}</span>{r.material_finish ? ` · ${r.material_finish}` : ""}</div>
                  <div className="flex items-center justify-between gap-1 mt-1">
                    <span className="text-sm font-semibold font-mono">{r.mrp ? inrFull(r.mrp) : "—"}</span>
                    {!r.virtual && <StockBadge item={r} />}
                  </div>
                </div>
              </button>
              <button type="button" onClick={() => add(r)} className="m-2 mt-0 py-2 rounded-lg bg-[var(--color-primary,#2563eb)] text-white text-sm font-semibold flex items-center justify-center gap-1"
                      data-testid={`walk-add-${r.sku}`}><Plus size={15} /> {n ? "One more" : "Add"}</button>
            </div>
          );
        })}
      </div>
      {!loading && rows.length === 0 && <div className="text-center text-sm text-[var(--color-text-muted,#6b7280)] py-12">No products here. Try another floor or fewer words.</div>}
      {loading && <div className="text-center text-sm text-[var(--color-text-muted,#6b7280)] py-4">Loading…</div>}
      {more && !loading && <div className="text-center mt-3"><button type="button" onClick={() => fetchPage(rows.length)} className="btn-ghost">Show more</button></div>}

      {/* Basket bar */}
      <div className="fixed bottom-0 inset-x-0 z-30 p-3 pointer-events-none">
        <button type="button" onClick={() => setBasket(true)} disabled={!lines.length}
                className="pointer-events-auto max-w-xl mx-auto w-full flex items-center gap-3 px-4 py-3 rounded-2xl shadow-xl bg-[var(--color-text,#111827)] text-white disabled:opacity-60"
                data-testid="walk-basket-bar">
          <ShoppingBag size={18} />
          <span className="text-sm text-left flex-1">{lines.length ? `${lines.length} product${lines.length > 1 ? "s" : ""} · ${pcs} pcs` : "Tap products to add them"}</span>
          {lines.length > 0 && <span className="font-mono font-semibold">≈ {inrFull(Math.round(approx))}</span>}
        </button>
      </div>

      {basket && (
        <Basket lines={lines} setQty={setQty} patch={patch} rooms={rooms} lineMrp={lineMrp} approx={approx}
                cust={cust} setCust={setCust} division={division} setDivision={setDivision} divisions={divisions}
                busy={busy} onMake={make} onClose={() => setBasket(false)} onClear={() => { if (window.confirm("Empty the basket?")) { setLines([]); setBasket(false); } }} />
      )}
      {scan && <Scanner onCode={onScan} onClose={() => setScan(false)} />}
    </div>
  );
}

function Sheet({ title, onClose, children, footer, testid }) {
  useEffect(() => {
    const k = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", k);
    return () => document.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-[70] bg-black/40 flex items-end sm:items-center justify-center" onClick={onClose}>
      <div role="dialog" aria-label={title} onClick={(e) => e.stopPropagation()} data-testid={testid}
           className="bg-white w-full sm:max-w-xl rounded-t-2xl sm:rounded-2xl shadow-2xl flex flex-col max-h-[92vh]">
        <div className="flex items-center gap-2 px-4 py-3 border-b">
          <h2 className="font-semibold flex-1">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1.5 rounded-md hover:bg-black/5"><X size={18} /></button>
        </div>
        <div className="flex-1 overflow-y-auto">{children}</div>
        {footer}
      </div>
    </div>
  );
}

function Basket({ lines, setQty, patch, rooms, lineMrp, approx, cust, setCust, division, setDivision, divisions, busy, onMake, onClose, onClear }) {
  const [typed, setTyped] = useState(!cust.customer_id && Boolean(cust.customer));
  const groups = [...new Set(lines.map((l) => l.room || ""))];
  const field = "w-full px-3 py-2.5 rounded-lg border border-[var(--color-border,#e5e7eb)] text-base outline-none focus:border-[var(--color-primary,#2563eb)]";
  return (
    <Sheet title="Basket" onClose={onClose} testid="walk-basket" footer={(
      <div className="border-t p-3 space-y-2 bg-[var(--color-surface-2,#f9fafb)] rounded-b-2xl">
        <div className="flex items-baseline justify-between text-sm">
          <span>Approx. total incl. GST</span><span className="font-mono font-semibold text-base">{inrFull(Math.round(approx))}</span>
        </div>
        <button type="button" onClick={onMake} disabled={busy || !lines.length}
                className="w-full py-3 rounded-xl bg-[var(--color-primary,#2563eb)] text-white font-semibold flex items-center justify-center gap-2 disabled:opacity-60"
                data-testid="walk-make"><FileText size={17} /> {busy ? "Making quotation…" : "Make quotation"}</button>
      </div>
    )}>
      <div className="p-4 space-y-3 border-b">
        <div className="flex items-center justify-between">
          <span className="text-sm font-semibold">Customer</span>
          <button type="button" className="text-xs text-[var(--color-primary,#2563eb)]" onClick={() => setTyped(!typed)}>
            {typed ? "Pick a saved customer" : "New walk-in (type name & phone)"}
          </button>
        </div>
        {typed ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <input className={field} placeholder="Name" aria-label="Customer name" value={cust.customer} autoComplete="off"
                   onChange={(e) => setCust({ customer_id: "", customer: e.target.value, phone: cust.phone })} data-testid="walk-cust-name" />
            <input className={field} placeholder="Phone" aria-label="Customer phone" inputMode="tel" value={cust.phone}
                   onChange={(e) => setCust({ customer_id: "", customer: cust.customer, phone: e.target.value })} data-testid="walk-cust-phone" />
          </div>
        ) : (
          <CustomerProjectPicker customerId={cust.customer_id} withProject={false} division={division} testid="walk-cpp" compact
                                 onChange={({ customer }) => setCust({ customer_id: customer?.id || "", customer: customer?.name || "", phone: customer?.phone || "" })} />
        )}
        {divisions?.length > 1 && (
          <label className="flex items-center gap-2 text-sm">Division
            <select value={division} onChange={(e) => setDivision(e.target.value)} className="ml-auto px-2 py-1.5 rounded-lg border bg-white">
              {divisions.map((d) => <option key={d.id} value={d.slug}>{d.slug}</option>)}
            </select>
          </label>
        )}
      </div>
      {groups.map((g) => (
        <div key={g || "none"} className="px-4 py-2">
          {(groups.length > 1 || g) && <div className="text-xs font-semibold uppercase tracking-wide text-[var(--color-text-muted,#6b7280)] mb-1">{g || "No room"}</div>}
          <ul className="divide-y">
            {lines.map((l, idx) => (l.room || "") !== g ? null : (
              <li key={`${l.item.sku}-${idx}`} className="py-2.5 flex gap-3" data-testid={`walk-line-${l.item.sku}`}>
                <div className="w-14 h-14 rounded-lg bg-[var(--color-surface-2,#f3f4f6)] overflow-hidden shrink-0 grid place-items-center">
                  {l.item.thumb ? <img src={l.item.thumb} alt="" className="w-full h-full object-cover" /> : <Package size={18} className="text-[var(--color-text-muted,#9ca3af)]" />}
                </div>
                <div className="flex-1 min-w-0 space-y-1.5">
                  <div className="flex items-start gap-2">
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-medium leading-snug">{l.item.name}</div>
                      <div className="text-[11px] text-[var(--color-text-muted,#6b7280)] font-mono">{l.item.sku}</div>
                    </div>
                    <span className="text-sm font-mono font-semibold">{inrFull(Math.round(lineMrp(l)))}</span>
                  </div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <div className="flex items-center gap-1">
                      <button type="button" onClick={() => setQty(idx, l.qty - 1)} aria-label="One less" className="w-8 h-8 rounded-lg border grid place-items-center">
                        {l.qty === 1 ? <Trash2 size={14} /> : <Minus size={14} />}</button>
                      <span className="w-8 text-center font-semibold" data-testid={`walk-qty-${l.item.sku}`}>{l.qty}</span>
                      <button type="button" onClick={() => setQty(idx, l.qty + 1)} aria-label="One more" className="w-8 h-8 rounded-lg border grid place-items-center"><Plus size={14} /></button>
                    </div>
                    <select value={l.room || ""} onChange={(e) => patch(idx, { room: e.target.value })} aria-label="Room" className="text-xs px-2 py-1.5 rounded-lg border bg-white max-w-[9rem]">
                      <option value="">No room</option>
                      {rooms.map((r) => <option key={r} value={r}>{r}</option>)}
                    </select>
                    <input type="number" inputMode="decimal" min="0" placeholder="Special rate" aria-label={`Special rate before GST for ${l.item.name}`}
                           value={l.rate ?? ""} onChange={(e) => patch(idx, { rate: e.target.value === "" ? null : e.target.value })}
                           className="text-xs px-2 py-1.5 rounded-lg border w-28" />
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </div>
      ))}
      <div className="px-4 pb-4 pt-1 text-xs text-[var(--color-text-muted,#6b7280)] flex items-center gap-3">
        <span className="flex-1">Prices from the MRP and price breaks; a special rate is before GST. The quotation is priced on the server.</span>
        <button type="button" onClick={onClear} className="text-[var(--color-danger,#dc2626)] shrink-0">Empty basket</button>
      </div>
    </Sheet>
  );
}

function Scanner({ onCode, onClose }) {
  const video = useRef(null);
  const cb = useRef(onCode);
  cb.current = onCode;
  const [err, setErr] = useState("");
  useEffect(() => {
    let stream; let stop = false; let timer;
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        if (stop) return;
        video.current.srcObject = stream;
        await video.current.play();
        const det = new window.BarcodeDetector();
        const tick = async () => {
          if (stop) return;
          try {
            const found = await det.detect(video.current);
            if (found?.length) { cb.current(found[0].rawValue); return; }
          } catch { /* frame not ready */ }
          timer = setTimeout(tick, 250);
        };
        tick();
      } catch { setErr("The camera isn't available. Allow camera access, or search instead."); }
    })();
    return () => { stop = true; clearTimeout(timer); stream?.getTracks().forEach((t) => t.stop()); };
  }, []);
  return (
    <Sheet title="Scan a product tag" onClose={onClose} testid="walk-scanner">
      <div className="p-4 space-y-2">
        {err ? <div className="text-sm text-[var(--color-danger,#dc2626)]">{err}</div>
          : <video ref={video} playsInline muted className="w-full rounded-xl bg-black aspect-[4/3] object-cover" />}
        <p className="text-xs text-[var(--color-text-muted,#6b7280)]">Point at the barcode or QR code on the tag. It reads the product code (SKU).</p>
      </div>
    </Sheet>
  );
}

function Made({ quote, onNew }) {
  const [sharing, setSharing] = useState(false);
  const name = `Quotation ${quote.quote_no || quote.id}`;
  const canShareFiles = typeof navigator !== "undefined" && typeof navigator.canShare === "function";
  const text = `Dear ${quote.customer || "Sir/Madam"}, thank you for visiting MADIO. Your quotation ${quote.quote_no || ""} `
    + `comes to ${inrFull(quote.grand_total || 0)} (incl. GST).`;
  const share = async () => {
    setSharing(true);
    try {
      const { data } = await api.get(`/quotes/${quote.id}/pdf`, { skipCache: true, responseType: "blob" });
      const file = new File([data], `${name.replace(/[\\/:*?"<>|]+/g, "-")}.pdf`, { type: "application/pdf" });
      if (canShareFiles && navigator.canShare({ files: [file] })) await navigator.share({ files: [file], text });
      else await downloadPdf(`/quotes/${quote.id}/pdf`, name);
    } catch (e) {
      if (e?.name !== "AbortError") toast.error("Couldn't share the PDF; download it instead");
    } finally { setSharing(false); }
  };
  const btn = "w-full py-3 rounded-xl font-semibold flex items-center justify-center gap-2 border";
  return (
    <div className="max-w-md mx-auto px-4 py-6 space-y-4" data-testid="walk-made">
      <div className="text-center space-y-1">
        <div className="mx-auto w-12 h-12 rounded-full bg-emerald-100 text-emerald-700 grid place-items-center"><Check size={24} /></div>
        <h1 className="text-lg font-semibold">Quotation {quote.quote_no} made</h1>
        <p className="text-sm text-[var(--color-text-muted,#6b7280)]">{quote.customer}{quote.phone ? ` · ${quote.phone}` : ""}</p>
        <p className="text-2xl font-mono font-semibold" data-testid="walk-made-total">{inrFull(quote.grand_total || 0)}</p>
        <p className="text-xs text-[var(--color-text-muted,#6b7280)]">incl. GST</p>
      </div>
      <button type="button" onClick={share} disabled={sharing} className={`${btn} bg-[var(--color-primary,#2563eb)] text-white border-transparent`} data-testid="walk-share-pdf">
        {canShareFiles ? <Share2 size={17} /> : <Download size={17} />} {sharing ? "Preparing PDF…" : canShareFiles ? "Share PDF (WhatsApp, email…)" : "Download PDF"}
      </button>
      {canShareFiles && (
        <button type="button" onClick={() => downloadPdf(`/quotes/${quote.id}/pdf`, name).catch(() => toast.error("Couldn't download"))} className={btn}>
          <Download size={17} /> Download PDF
        </button>
      )}
      {quote.phone && (
        <a href={waHref(quote.phone, text)} target="_blank" rel="noreferrer" className={btn}><MessageCircle size={17} /> WhatsApp message</a>
      )}
      <Link to={`/quotes/ws/${quote.id}`} className={btn}><FileText size={17} /> Open in Quote Workspace</Link>
      <button type="button" onClick={onNew} className="w-full py-2 text-sm text-[var(--color-primary,#2563eb)]" data-testid="walk-new">Start a new store walk</button>
    </div>
  );
}
