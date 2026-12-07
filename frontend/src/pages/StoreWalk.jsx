import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Search, X, Package, Plus, Minus, Trash2, ShoppingBag, ScanLine, FileText, Share2, Download,
         MessageCircle, Footprints, Check, Store, BookOpen, User, PenLine, Camera } from "lucide-react";
import api from "@/lib/api";
import { inrFull, todayIST } from "@/lib/format";
import { downloadPdf } from "@/lib/pdf";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import { StockBadge, StockSplit, rateFromMrp } from "@/components/ProductPicker";
import useStockCheck, { toOrderNames } from "@/lib/useStockCheck";
import { waHref } from "@/components/products/productText";
import PhoneField from "@/components/PhoneField";
import { displayPhone, validatePhoneForCountry } from "@/lib/phone";

const PAGE = 30;
const ROOMS = ["Living Room", "Dining", "Master Bedroom", "Bedroom 2", "Kids Room", "Study", "Outdoor"];
const draftKey = (uid) => `store-walk:${uid || "me"}`;
const chip = (on) => `shrink-0 text-sm px-3 py-1.5 rounded-full border whitespace-nowrap ${on
  ? "bg-[var(--color-primary,#2563eb)] text-white border-transparent" : "bg-white border-[var(--color-border,#e5e7eb)]"}`;

/** The product code a scan read: a price tag's QR holds the app's scan address (…/scan/<code>), a barcode the code. */
export function codeFromScan(raw) {
  const v = String(raw || "").trim();
  const m = v.match(/\/scan\/([^/?#]+)/);
  if (!m) return v;
  try { return decodeURIComponent(m[1]); } catch { return m[1]; }
}

/** MRP-basis price for a quantity: the best price break the quantity reaches, else the MRP (GST included). */
const QUOTE_GST_PCT = 18;     // a new quotation's GST rate (division preset `tax_pct`)

function unitMrp(item, qty) {
  const tiers = (item.price_tiers || []).filter((t) => qty >= Number(t.min_qty || 0)).sort((a, b) => b.min_qty - a.min_qty);
  return Number(tiers[0]?.price ?? item.mrp) || 0;
}
const NO_CUST = { customer_id: "", customer: "", phone: "" };
const PHOTO_MAX = 340_000;           // the server keeps a hand-added product's photo up to 350,000 characters

/** A phone photo shrunk to a small JPEG data: URL (longest side 800 px, then smaller until it fits). */
async function shrinkPhoto(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = url; });
    for (const [side, quality] of [[800, 0.72], [640, 0.6], [480, 0.5]]) {
      const k = Math.min(1, side / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      const out = c.toDataURL("image/jpeg", quality);
      if (out.length <= PHOTO_MAX) return out;
    }
    return "";
  } finally { URL.revokeObjectURL(url); }
}
const loadDraft = (uid) => {
  try { return JSON.parse(localStorage.getItem(draftKey(uid)) || "null") || null; } catch { return null; }
};

/**
 * Store Walk: build a quotation on a phone while walking a customer through the showroom floors. Link the customer
 * first (or type a walk-in), then pick from what stands in the store (by floor, search, or a scanned tag), from
 * vendor catalogues (made to order), or add a product by hand from a vendor's book (name, size, finish, price,
 * photo). Products go into the current room, and "Make quotation" saves it in one go, priced on the server like any
 * quotation (MRP, price breaks, division GST). The PDF is then ready to share on WhatsApp. The basket is kept on
 * this phone until the quotation is made, so a lost signal or a reload loses nothing.
 */
export default function StoreWalk() {
  const { user } = useAuth();
  const { divisions } = useTenantConfig();
  const saved = useRef(loadDraft(user?.id)).current;
  const [lines, setLines] = useState(saved?.lines || []);          // [{ item, qty, room, rate? }]
  const [room, setRoom] = useState(saved?.room || "");
  const [rooms, setRooms] = useState(saved?.rooms || ROOMS);
  const [cust, setCust] = useState(saved?.cust || NO_CUST);
  const [source, setSource] = useState(saved?.source || "stock");   // stock (in our store) | virtual (vendor catalogues)
  const [inStock, setInStock] = useState(false);
  const [custOpen, setCustOpen] = useState(false);
  const [manual, setManual] = useState(false);
  const [division, setDivision] = useState(saved?.division || "Furniture");
  // Stock for what is in the basket (the same item in two rooms shares its stock). docs/QUOTATIONS.md
  const split = useStockCheck(lines.map((l) => ({ sku: l.item.virtual || l.item.manual ? "" : l.item.sku, qty: l.qty })), division);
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
    try { localStorage.setItem(draftKey(user?.id), JSON.stringify({ lines, room, rooms, cust, division, source })); } catch { /* private mode or full */ }
  }, [lines, room, rooms, cust, division, source, user?.id]);
  useEffect(() => {
    api.get("/inventory/lookup/facets").then(({ data }) => setFloors(data?.floors || [])).catch(() => setFloors([]));
  }, []);

  const fetchPage = useCallback((offset) => {
    const id = ++reqId.current;
    // One source at a time, so paging never skips a product: what stands in the store, or vendor catalogues.
    const p = new URLSearchParams({ q: q.trim(), limit: String(PAGE), offset: String(offset), thumbs: "true", source });
    if (source === "stock" && floor) p.set("floor", floor);
    if (source === "stock" && inStock) p.set("in_stock", "true");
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
  }, [q, floor, source, inStock]);
  useEffect(() => {
    const t = setTimeout(() => fetchPage(0), 250);
    return () => clearTimeout(t);
  }, [fetchPage]);

  const keyOf = (item, r) => `${item.sku || item.key}|${r}`;
  const inBasket = (item) => lines.filter((l) => l.item.sku && l.item.sku === item.sku).reduce((a, l) => a + l.qty, 0);
  const add = (item, n = 1) => setLines((ls) => {
    const i = ls.findIndex((l) => keyOf(l.item, l.room) === keyOf(item, room));
    if (i >= 0) return ls.map((l, j) => (j === i ? { ...l, qty: l.qty + n } : l));
    return [...ls, { item, qty: n, room }];
  });
  // One less of a product from its card: the line in the room being filled, else the last line holding it.
  const less = (item) => setLines((ls) => {
    let i = ls.findIndex((l) => keyOf(l.item, l.room) === keyOf(item, room));
    if (i < 0) i = ls.map((l) => l.item.sku).lastIndexOf(item.sku);
    if (i < 0) return ls;
    return ls[i].qty <= 1 ? ls.filter((_, j) => j !== i) : ls.map((l, j) => (j === i ? { ...l, qty: l.qty - 1 } : l));
  });
  const addManual = ({ item, qty, room: r }) => { setLines((ls) => [...ls, { item, qty, room: r }]); toast.success(`Added ${item.name}`); };
  const setQty = (idx, qty) => setLines((ls) => (qty <= 0 ? ls.filter((_, j) => j !== idx) : ls.map((l, j) => (j === idx ? { ...l, qty } : l))));
  const patch = (idx, p) => setLines((ls) => ls.map((l, j) => (j === idx ? { ...l, ...p } : l)));
  // Line amounts are before GST, like stock prices; the approximate total adds GST once on the whole, at the
  // quotation's own rate (the division's standard 18%), as the quotation will, not at each item's rate.
  const lineMrp = (l) => (l.rate != null && l.rate !== "" ? Number(l.rate) : unitMrp(l.item, l.qty)) * l.qty;
  const pcs = lines.reduce((a, l) => a + l.qty, 0);
  const approx = lines.reduce((a, l) => a + lineMrp(l), 0) * (1 + QUOTE_GST_PCT / 100);

  const addRoom = () => {
    const name = (window.prompt("Room or area name") || "").trim().slice(0, 40);
    if (!name) return;
    if (!rooms.includes(name)) setRooms([...rooms, name]);
    setRoom(name);
  };
  const onScan = async (code) => {
    setScan(false);
    const value = codeFromScan(code);
    if (!value) return;
    try {
      let { data } = await api.get(`/inventory/lookup?skus=${encodeURIComponent(value)}`, { skipCache: true });
      if (!data?.length) ({ data } = await api.get(`/inventory/lookup?q=${encodeURIComponent(value)}&limit=2&thumbs=true`, { skipCache: true }));
      if (data?.length === 1) { add(data[0]); toast.success(`Added ${data[0].name}`); }
      else { setQ(value); setFloor(""); setSource("stock"); toast(data?.length ? "Several products match; pick one" : `No product with code ${value}`); }
    } catch { toast.error("Couldn't look that code up"); }
  };

  // A tag scanned with the phone's own camera opens /scan/<code>, which lands here with ?add=<code>.
  const scanned = useRef(false);
  useEffect(() => {
    if (scanned.current) return;
    scanned.current = true;
    const code = new URLSearchParams(window.location.search).get("add");
    if (!code) return;
    window.history.replaceState(null, "", window.location.pathname);
    onScan(code);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const make = async () => {
    if (!lines.length || busy) return;
    if (!cust.customer_id && !cust.customer.trim()) { toast("Link the customer first"); setCustOpen(true); return; }
    if (!cust.customer_id && cust.phone && !/^\+?\d[\d\s-]{8,}$/.test(cust.phone.trim())) { toast.error("Check the phone number"); setCustOpen(true); return; }
    setBusy(true);
    try {
      const { data } = await api.post("/quotes", {
        quote_no: "", date: todayIST(), customer: cust.customer.trim(), customer_id: cust.customer_id,
        phone: cust.phone.trim(), division, stage: "Quoted", mode: "Walk-in", terms: [],
        line_items: lines.map((l) => {
          const typed = l.rate != null && l.rate !== "";
          return { sku: l.item.sku || "", name: l.item.name, qty: l.qty, group: l.room || "", price_auto: !typed && !l.item.manual,
                   unit_price: typed ? Number(l.rate) : rateFromMrp(l.item.mrp || 0),
                   // Added by hand: its size / finish print under the name, and its photo beside it.
                   ...(l.item.manual ? { specs: l.item.specs || {}, image_url: l.item.thumb || "" } : {}) };
        }),
      });
      // The server prices the lines after saving; its workspace has the final totals.
      const ws = await api.get(`/quotes/${data.id}/workspace`, { skipCache: true }).then((r) => r.data).catch(() => null);
      setDone({ ...data, ...(ws?.quote || {}), grand_total: ws?.totals?.grand_total ?? ws?.quote?.grand_total ?? data.grand_total });
      const toOrder = toOrderNames(lines, split, (l) => l.item.name);
      if (toOrder.length) toast.warning(`Not all in stock: ${toOrder.join(", ")}. Tell the customer these are made to order.`, { duration: 8000 });
      setLines([]); setBasket(false);
      try { localStorage.removeItem(draftKey(user?.id)); } catch { /* ignore */ }
    } catch (e) {
      const d = e?.response?.data?.detail;
      toast.error(typeof d === "string" ? d : "Couldn't make the quotation; your basket is kept, try again");
    } finally { setBusy(false); }
  };

  if (done) return <Made quote={done} onNew={() => { setDone(null); setCust(NO_CUST); setRoom(""); }} />;

  return (
    <div className="max-w-5xl mx-auto px-3 sm:px-6 pb-28" data-testid="store-walk">
      {/* Sticky search + floors + rooms */}
      <div className="sticky top-0 z-20 bg-[var(--color-bg,#f8fafc)] pt-2 pb-2 space-y-2">
        <div className="flex items-center gap-2">
          <h1 className="font-semibold text-lg flex items-center gap-2 mr-auto"><Footprints size={18} /> Store walk</h1>
          <Link to="/quotes" className="text-sm text-[var(--color-text-muted,#6b7280)] hover:underline">All quotations</Link>
        </div>
        <button type="button" onClick={() => setCustOpen(true)} data-testid="walk-customer"
                className={`w-full flex items-center gap-2 px-3 py-2 rounded-xl border text-left ${cust.customer
                  ? "bg-white border-[var(--color-border,#e5e7eb)]" : "bg-amber-50 border-amber-200"}`}>
          <User size={16} className="shrink-0" />
          {cust.customer ? (
            <span className="min-w-0 flex-1 text-sm truncate"><b>{cust.customer}</b>{cust.phone ? ` · ${displayPhone(cust.phone)}` : ""}
              {!cust.customer_id && <span className="text-xs text-[var(--color-text-muted,#6b7280)]"> · new walk-in</span>}</span>
          ) : <span className="flex-1 text-sm font-medium">Link the customer</span>}
          <span className="text-xs text-[var(--color-primary,#2563eb)] shrink-0">{cust.customer ? "Change" : "Pick or add"}</span>
        </button>
        <div className="flex gap-2">
          <div className="flex flex-1 rounded-xl bg-[var(--color-surface-2,#eef0f3)] p-1 text-sm" role="group" aria-label="Products from">
            {[["stock", "In our store", Store], ["virtual", "Vendor catalogues", BookOpen]].map(([k, l, Icon]) => (
              <button key={k} type="button" onClick={() => setSource(k)} aria-pressed={source === k} data-testid={`walk-source-${k}`}
                      className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-lg ${source === k ? "bg-white shadow-sm font-semibold" : "text-[var(--color-text-muted,#4b5563)]"}`}>
                <Icon size={15} /> {l}
              </button>
            ))}
          </div>
          <button type="button" onClick={() => setManual(true)} aria-label="Add a product by hand" data-testid="walk-manual"
                  className="px-3 rounded-xl border border-[var(--color-border,#e5e7eb)] bg-white flex items-center gap-1 text-sm"><PenLine size={16} /><span className="hidden sm:inline">By hand</span></button>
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
        {source === "stock" && (
          <div className="flex gap-1.5 overflow-x-auto -mx-1 px-1 pb-0.5 items-center" aria-label="Floor or place" role="group">
            {["", ...floors].map((f) => (
              <button key={f || "all"} type="button" onClick={() => setFloor(f)} aria-pressed={floor === f} className={chip(floor === f)}
                      data-testid={`walk-floor-${f || "all"}`}>{f || "Everywhere"}</button>
            ))}
            <label className="shrink-0 flex items-center gap-1.5 text-sm px-2 whitespace-nowrap">
              <input type="checkbox" checked={inStock} onChange={(e) => setInStock(e.target.checked)} data-testid="walk-in-stock" /> Available now
            </label>
          </div>
        )}
        {source === "virtual" && (
          <p className="text-xs text-[var(--color-text-muted,#6b7280)]">
            Made to order from vendor catalogues, at MADIO's price. Not in the list? <button type="button" onClick={() => setManual(true)}
              className="text-[var(--color-primary,#2563eb)] font-medium">Add it by hand</button>.
          </p>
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
                  {!r.virtual && (r.places?.length > 0 || (r.location && !floor)) && (
                    <span className="absolute bottom-1.5 left-1.5 right-1.5 text-[10px] px-1.5 py-0.5 rounded bg-black/60 text-white leading-snug" data-testid={`walk-places-${r.sku}`}>
                      {r.places?.length > 0 ? r.places.map((p) => `${p.qty} ${p.location}`).join(" · ") : r.location}
                    </span>
                  )}
                  {r.virtual && <span className="absolute bottom-1.5 left-1.5 text-[10px] px-1.5 py-0.5 rounded bg-black/60 text-white">Made to order</span>}
                  {r.set && <span className="absolute top-1.5 left-1.5 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[var(--color-primary,#2563eb)] text-white" data-testid={`walk-set-${r.sku}`}>Set{r.configuration ? ` ${r.configuration}` : ""}</span>}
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
              {n ? (
                <div className="m-2 mt-0 flex items-center gap-1.5" data-testid={`walk-stepper-${r.sku}`}>
                  <button type="button" onClick={() => less(r)} aria-label={n === 1 ? `Remove ${r.name}` : `One less ${r.name}`}
                          className="w-10 py-2 rounded-lg border border-[var(--color-border,#e5e7eb)] grid place-items-center"
                          data-testid={`walk-less-${r.sku}`}>{n === 1 ? <Trash2 size={15} /> : <Minus size={15} />}</button>
                  <span className="flex-1 text-center text-sm font-semibold">{n} added</span>
                  <button type="button" onClick={() => add(r)} aria-label={`One more ${r.name}`}
                          className="w-10 py-2 rounded-lg bg-[var(--color-primary,#2563eb)] text-white grid place-items-center"
                          data-testid={`walk-add-${r.sku}`}><Plus size={15} /></button>
                </div>
              ) : (
                <button type="button" onClick={() => add(r)} className="m-2 mt-0 py-2 rounded-lg bg-[var(--color-primary,#2563eb)] text-white text-sm font-semibold flex items-center justify-center gap-1"
                        data-testid={`walk-add-${r.sku}`}><Plus size={15} /> Add</button>
              )}
            </div>
          );
        })}
      </div>
      {!loading && rows.length === 0 && (
        <div className="text-center text-sm text-[var(--color-text-muted,#6b7280)] py-12 space-y-3">
          <div>{source === "stock" ? "Nothing in the store matches. Try another floor, fewer words, or the vendor catalogues."
            : "No catalogue product matches."}</div>
          <button type="button" onClick={() => setManual(true)} className="btn-ghost inline-flex items-center gap-1.5"><PenLine size={15} /> Add a product by hand</button>
        </div>
      )}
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
        <Basket lines={lines} split={split} setQty={setQty} patch={patch} rooms={rooms} lineMrp={lineMrp} approx={approx}
                cust={cust} onCustomer={() => setCustOpen(true)} division={division} setDivision={setDivision} divisions={divisions}
                busy={busy} onMake={make} onClose={() => setBasket(false)} onClear={() => { if (window.confirm("Empty the basket?")) { setLines([]); setBasket(false); } }} />
      )}
      {scan && <Scanner onCode={onScan} onClose={() => setScan(false)} />}
      {custOpen && <CustomerSheet cust={cust} division={division} onSave={(c) => { setCust(c); setCustOpen(false); }} onClose={() => setCustOpen(false)} />}
      {manual && <ManualSheet rooms={rooms} room={room} onAdd={(x) => { addManual(x); setManual(false); }} onClose={() => setManual(false)} />}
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

function Basket({ lines, split = [], setQty, patch, rooms, lineMrp, approx, cust, onCustomer, division, setDivision, divisions, busy, onMake, onClose, onClear }) {
  const groups = [...new Set(lines.map((l) => l.room || ""))];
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
        <button type="button" onClick={onCustomer} className="w-full flex items-center gap-2 text-left" data-testid="walk-basket-customer">
          <User size={16} />
          <span className="flex-1 min-w-0 text-sm truncate">{cust.customer ? <><b>{cust.customer}</b>{cust.phone ? ` · ${displayPhone(cust.phone)}` : ""}</>
            : <span className="text-[var(--color-danger,#dc2626)] font-medium">No customer linked yet</span>}</span>
          <span className="text-xs text-[var(--color-primary,#2563eb)]">{cust.customer ? "Change" : "Link"}</span>
        </button>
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
              <li key={`${l.item.sku || l.item.key}-${idx}`} className="py-2.5 flex gap-3" data-testid={`walk-line-${l.item.sku || "manual"}`}>
                <div className="w-14 h-14 rounded-lg bg-[var(--color-surface-2,#f3f4f6)] overflow-hidden shrink-0 grid place-items-center">
                  {l.item.thumb ? <img src={l.item.thumb} alt="" className="w-full h-full object-cover" /> : <Package size={18} className="text-[var(--color-text-muted,#9ca3af)]" />}
                </div>
                <div className="flex-1 min-w-0 space-y-1.5">
                  <div className="flex items-start gap-2">
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-medium leading-snug">{l.item.name}</div>
                      <div className="text-[11px] text-[var(--color-text-muted,#6b7280)] flex flex-wrap items-center gap-1.5">
                        {l.item.manual ? ["Added by hand", l.item.specs?.size, l.item.specs?.colour].filter(Boolean).join(" · ")
                          : <span className="font-mono">{l.item.sku}</span>}
                        {!l.item.virtual && <StockSplit split={split[idx]} testId={`walk-stock-${l.item.sku || "manual"}`} />}
                      </div>
                    </div>
                    <div className="flex flex-col items-end gap-1">
                      <span className="text-sm font-mono font-semibold">{inrFull(Math.round(lineMrp(l)))}</span>
                      <button type="button" onClick={() => setQty(idx, 0)} aria-label={`Remove ${l.item.name}`}
                              className="text-xs text-[var(--color-danger,#dc2626)] flex items-center gap-1"
                              data-testid={`walk-remove-${l.item.sku || "manual"}`}><X size={13} /> Remove</button>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <div className="flex items-center gap-1">
                      <button type="button" onClick={() => setQty(idx, l.qty - 1)} aria-label="One less" className="w-8 h-8 rounded-lg border grid place-items-center">
                        {l.qty === 1 ? <Trash2 size={14} /> : <Minus size={14} />}</button>
                      <span className="w-8 text-center font-semibold" data-testid={`walk-qty-${l.item.sku || "manual"}`}>{l.qty}</span>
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

const field = "w-full px-3 py-2.5 rounded-lg border border-[var(--color-border,#e5e7eb)] text-base outline-none focus:border-[var(--color-primary,#2563eb)]";

/** Link the quotation to a saved customer (search, or add one there), or note a new walk-in by name and phone. */
function CustomerSheet({ cust, division, onSave, onClose }) {
  const [typed, setTyped] = useState(!cust.customer_id && Boolean(cust.customer));
  const [walkIn, setWalkIn] = useState(cust.customer_id ? NO_CUST : cust);
  return (
    <Sheet title="Customer" onClose={onClose} testid="walk-customer-sheet" footer={typed && (
      <div className="border-t p-3">
        <button type="button" disabled={!walkIn.customer.trim()} onClick={() => {
                  const ph = validatePhoneForCountry(walkIn.phone, walkIn.phone_country_code || "+91");
                  if (!ph.valid) { toast.error(ph.message); return; }
                  // An Indian number as its 10 digits; another country's with its +code (the quotation keeps one text).
                  const n = ph.normalized;
                  onSave({ ...walkIn, phone: ph.code === "+91" || !n || n.startsWith("+") ? n : `${ph.code}${n}`, customer_id: "" });
                }}
                className="w-full py-3 rounded-xl bg-[var(--color-primary,#2563eb)] text-white font-semibold disabled:opacity-60" data-testid="walk-cust-save">Use this customer</button>
      </div>
    )}>
      <div className="p-4 space-y-3">
        <div className="flex rounded-xl bg-[var(--color-surface-2,#eef0f3)] p-1 text-sm" role="group">
          {[[false, "Saved customer"], [true, "New walk-in"]].map(([v, l]) => (
            <button key={l} type="button" onClick={() => setTyped(v)} aria-pressed={typed === v}
                    className={`flex-1 py-1.5 rounded-lg ${typed === v ? "bg-white shadow-sm font-semibold" : ""}`}>{l}</button>
          ))}
        </div>
        {typed ? (
          <>
            <input className={field} placeholder="Name" aria-label="Customer name" value={walkIn.customer} autoComplete="off"
                   onChange={(e) => setWalkIn({ ...walkIn, customer: e.target.value })} data-testid="walk-cust-name" />
            <PhoneField value={walkIn.phone} code={walkIn.phone_country_code || "+91"} placeholder="Phone (optional)" ariaLabel="Customer phone"
                        testId="walk-cust-phone" onChange={(phone) => setWalkIn((w) => ({ ...w, phone }))}
                        onCodeChange={(c) => setWalkIn((w) => ({ ...w, phone_country_code: c }))} />
            <p className="text-xs text-[var(--color-text-muted,#6b7280)]">Phone is optional: some customers only give their name. With a phone, they are saved as a customer with the quotation (or the quotation goes to the customer already on file with that number).</p>
          </>
        ) : (
          <>
            <CustomerProjectPicker includeWalkIns customerId={cust.customer_id} withProject={false} division={division} testid="walk-cpp"
                                   onChange={({ customer }) => customer && onSave({ customer_id: customer.id, customer: customer.name || "", phone: customer.phone || "" })} />
            <p className="text-xs text-[var(--color-text-muted,#6b7280)]">Search by name or phone. Not found? Add them from the search, or use "New walk-in".</p>
          </>
        )}
        {cust.customer && (
          <button type="button" onClick={() => onSave(NO_CUST)} className="text-xs text-[var(--color-danger,#dc2626)]">Remove {cust.customer} from this quotation</button>
        )}
      </div>
    </Sheet>
  );
}

/** A product that isn't in the store or the CRM's catalogues, e.g. from a vendor's book: typed in with its
 * selling price (before GST, like the MRP on a tag), size, finish and a photo; it prints on the quotation like any line. */
function ManualSheet({ rooms, room, onAdd, onClose }) {
  const [f, setF] = useState({ name: "", size: "", colour: "", price: "", qty: 1, room, photo: "" });
  const [shrinking, setShrinking] = useState(false);
  const price = Number(f.price) || 0;
  const ok = f.name.trim() && price > 0 && f.qty > 0;
  const pick = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setShrinking(true);
    try {
      const photo = await shrinkPhoto(file);
      if (!photo) toast.error("That photo is too large; try again closer in");
      setF((x) => ({ ...x, photo }));
    } catch { toast.error("Couldn't read that photo"); } finally { setShrinking(false); }
  };
  const add = () => onAdd({
    qty: Number(f.qty) || 1, room: f.room,
    item: { key: `m-${Date.now()}`, manual: true, sku: "", name: f.name.trim().slice(0, 200), mrp: price, gst_pct: 18,
            thumb: f.photo, specs: { ...(f.size.trim() ? { size: f.size.trim() } : {}), ...(f.colour.trim() ? { colour: f.colour.trim() } : {}) } },
  });
  return (
    <Sheet title="Add a product by hand" onClose={onClose} testid="walk-manual-sheet" footer={(
      <div className="border-t p-3">
        <button type="button" onClick={add} disabled={!ok || shrinking} data-testid="walk-manual-add"
                className="w-full py-3 rounded-xl bg-[var(--color-primary,#2563eb)] text-white font-semibold disabled:opacity-60">
          Add {ok ? `· ${inrFull(Math.round(price * (Number(f.qty) || 1)))}` : "to basket"}
        </button>
      </div>
    )}>
      <div className="p-4 space-y-3">
        <p className="text-xs text-[var(--color-text-muted,#6b7280)]">For something from a vendor's catalogue or book that isn't listed. Write MADIO's description; the vendor's name never goes on the quotation.</p>
        <input className={field} placeholder="Product name *" aria-label="Product name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} data-testid="walk-manual-name" />
        <div className="grid grid-cols-2 gap-2">
          <input className={field} placeholder="Size" aria-label="Size" value={f.size} onChange={(e) => setF({ ...f, size: e.target.value })} data-testid="walk-manual-size" />
          <input className={field} placeholder="Colour / finish" aria-label="Colour or finish" value={f.colour} onChange={(e) => setF({ ...f, colour: e.target.value })} data-testid="walk-manual-colour" />
        </div>
        <div className="grid grid-cols-2 gap-2">
          <label className="text-xs text-[var(--color-text-muted,#6b7280)]">Price per piece, before GST *
            <input className={`${field} mt-1`} type="number" inputMode="decimal" min="0" value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} data-testid="walk-manual-price" />
          </label>
          <label className="text-xs text-[var(--color-text-muted,#6b7280)]">Quantity
            <input className={`${field} mt-1`} type="number" inputMode="numeric" min="1" value={f.qty} onChange={(e) => setF({ ...f, qty: Math.max(1, Number(e.target.value) || 1) })} data-testid="walk-manual-qty" />
          </label>
        </div>
        <label className="flex items-center gap-2 text-sm">Room
          <select value={f.room} onChange={(e) => setF({ ...f, room: e.target.value })} className="ml-auto px-2 py-1.5 rounded-lg border bg-white">
            <option value="">No room</option>
            {rooms.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </label>
        <div className="flex items-center gap-3">
          <div className="w-20 h-20 rounded-lg bg-[var(--color-surface-2,#f3f4f6)] overflow-hidden grid place-items-center shrink-0">
            {f.photo ? <img src={f.photo} alt="" className="w-full h-full object-cover" /> : <Camera size={22} className="text-[var(--color-text-muted,#9ca3af)]" />}
          </div>
          <label className="btn-ghost inline-flex items-center gap-1.5 cursor-pointer">
            <Camera size={15} /> {shrinking ? "Preparing…" : f.photo ? "Retake photo" : "Photo (optional)"}
            <input type="file" accept="image/*" capture="environment" className="hidden" onChange={pick} data-testid="walk-manual-photo" />
          </label>
          {f.photo && <button type="button" onClick={() => setF({ ...f, photo: "" })} className="text-xs text-[var(--color-danger,#dc2626)]">Remove</button>}
        </div>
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
        <p className="text-sm text-[var(--color-text-muted,#6b7280)]">{quote.customer}{quote.phone ? ` · ${displayPhone(quote.phone)}` : ""}</p>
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
