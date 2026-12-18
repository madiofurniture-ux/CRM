import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft, Copy, Download, FileText, Image as ImageIcon, MessageCircle, Send } from "lucide-react";
import { API } from "@/lib/api";
import { inrFull } from "@/lib/format";

/** The architect portal (docs/STUDIO_PORTAL.md). /sp/:token is an architect's or interior designer's page: MADIO's
 * published kits with selling prices before GST, product pictures to download for renders, the kit PDF, and a link
 * to share a kit with their client. /sc/:token is that client's page: the kit, the PDF and "Ask for a quotation".
 * No login: the link is the permission. Never shows landing cost, margin or supplier. */
export default function StudioPortal({ kind = "architect" }) {
  const { token } = useParams();
  const client = kind === "client";
  const base = `${API}/public/${client ? "studio-client" : "studio"}/${encodeURIComponent(token)}`;
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [search] = useSearchParams();
  // ?kit= opens one kit straight away: the button on an email campaign's kit card links here.
  const [open, setOpen] = useState(() => (client ? null : (search.get("kit") || "").replace(/[^A-Za-z0-9_-]/g, "").slice(0, 64) || null));

  useEffect(() => {
    let live = true;
    getJson(base).then((body) => {
      if (!live) return;
      setData(body);
      document.title = `${client ? body.kit?.name || "Your furniture" : "Furniture kits"}${body.company?.name ? ` · ${body.company.name}` : ""}`;
    }).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [base, client]);

  return (
    <div className="min-h-screen bg-[var(--color-bg,#f3f3f3)] text-[var(--color-text,#181818)]" data-testid="studio-portal">
      <header className="border-b border-[var(--color-border,#e5e5e5)] bg-[var(--color-surface,#fff)]">
        <div className="max-w-5xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
          <span className="flex items-center gap-2 min-w-0">
            {data?.company?.logo_url && <img src={data.company.logo_url} alt="" className="h-7 w-auto" />}
            <span className="font-semibold tracking-wide truncate">{data?.company?.name || " "}</span>
          </span>
          <span className={`text-xs ${muted}`}>{client ? "Shared by your architect" : "Architect Studio"}</span>
        </div>
      </header>
      <main className="max-w-5xl mx-auto px-4 py-6 space-y-4">
        {!data && !error && <div className={`text-sm ${muted}`}>Opening…</div>}
        {error && (
          <div className={`${card} p-8 text-center space-y-2`} data-testid="studio-portal-error">
            <FileText className="mx-auto opacity-40" size={32} aria-hidden="true" />
            <p className="font-medium">{error}</p>
          </div>
        )}
        {data && client && <ClientPage data={data} base={base} />}
        {data && !client && (open
          ? <ArchitectKit base={base} kitId={open} back={() => setOpen(null)} />
          : <ArchitectHome data={data} onOpen={setOpen} />)}
        {data?.company && (data.company.phone || data.company.email) && (
          <footer className={`text-xs ${muted} text-center pt-4`}>
            {data.company.name}{data.company.phone ? ` · ${data.company.phone}` : ""}{data.company.email ? ` · ${data.company.email}` : ""}
          </footer>
        )}
      </main>
    </div>
  );
}

const muted = "text-[var(--color-text-muted,#666)]";
const card = "rounded-xl border border-[var(--color-border,#e5e5e5)] bg-[var(--color-surface,#fff)]";
const btn = "inline-flex items-center gap-1 rounded-lg border border-[var(--color-border,#ddd)] px-3 py-2 text-sm hover:bg-black/5 disabled:opacity-50";
const primary = "inline-flex items-center gap-1 rounded-lg bg-[var(--color-primary,#181818)] text-white px-3 py-2 text-sm disabled:opacity-50";
const field = "rounded-lg border border-[var(--color-border,#ddd)] bg-white px-3 py-2 text-sm";
const BAND = { within: "Inside its price band", below: "Below its price band", above: "Above its price band" };

async function getJson(url, init) {
  let r;
  try {
    r = await fetch(url, { headers: { Accept: "application/json", "Content-Type": "application/json" }, ...init });
  } catch {
    throw new Error("Couldn't reach the server. Check your connection and try again.");
  }
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "This link isn't valid.");
  return body;
}

function ArchitectHome({ data, onOpen }) {
  const [flat, setFlat] = useState("");
  const flats = useMemo(() => [...new Set(data.kits.map((k) => k.flat_type).filter(Boolean))], [data.kits]);
  const kits = data.kits.filter((k) => !flat || k.flat_type === flat);
  return (
    <>
      <div className={`${card} p-5 space-y-1`}>
        <div className={`text-sm ${muted}`}>For {data.architect.name}{data.architect.firm ? `, ${data.architect.firm}` : ""}</div>
        <h1 className="text-xl font-semibold">Furniture kits for your projects</h1>
        <p className={`text-sm ${muted}`}>
          Open a kit to see every piece, swap pieces, download pictures for your renders and the kit PDF, or share it with your
          client. Prices are before GST. {data.share_pct > 0 && `Your share on what your clients buy through your links is ${data.share_pct}%.`}
        </p>
      </div>
      {flats.length > 1 && (
        <div className="flex flex-wrap gap-2">
          {["", ...flats].map((f) => (
            <button key={f || "all"} type="button" onClick={() => setFlat(f)}
                    className={`rounded-full px-3 py-1 text-xs border ${flat === f ? "bg-black text-white border-black" : "border-[var(--color-border,#ddd)]"}`}>
              {f || "All"}
            </button>
          ))}
        </div>
      )}
      {!kits.length && <div className={`${card} p-6 text-sm ${muted}`}>No kits are offered right now. Ask MADIO for the latest.</div>}
      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {kits.map((k) => (
          <button key={k.id} type="button" onClick={() => onOpen(k.id)} className={`${card} p-3 text-left hover:shadow`} data-testid="portal-kit">
            {k.cover ? <img src={k.cover} alt="" className="w-full h-36 object-contain bg-white rounded" />
              : <div className="w-full h-36 rounded bg-black/5 flex items-center justify-center"><ImageIcon className="opacity-30" /></div>}
            <div className="mt-2 font-semibold leading-tight">{k.name}</div>
            <div className={`text-xs ${muted}`}>{[k.flat_type, k.range, k.pieces && `${k.pieces} pieces`].filter(Boolean).join(" · ")}</div>
            {k.price > 0 && <div className="mt-1 font-semibold">{inrFull(k.price)} <span className={`text-xs font-normal ${muted}`}>before GST</span></div>}
          </button>
        ))}
      </div>
    </>
  );
}

function ArchitectKit({ base, kitId, back }) {
  const [sel, setSel] = useState({});
  const [kit, setKit] = useState(null);
  const [err, setErr] = useState("");
  const [name, setName] = useState("");
  const [shared, setShared] = useState(null);
  const [busy, setBusy] = useState(false);
  const kitBase = `${base}/kits/${encodeURIComponent(kitId)}`;
  const query = Object.keys(sel).length ? `?selections=${encodeURIComponent(JSON.stringify(sel))}` : "";

  useEffect(() => {
    let live = true;
    getJson(kitBase + query).then((k) => live && (setKit(k), setErr(""))).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [kitBase, query]);

  const share = async () => {
    if (busy || !name.trim()) return;
    setBusy(true);
    try {
      const r = await getJson(`${base}/client-links`, { method: "POST", body: JSON.stringify({ kit_id: kitId, client_name: name, selections: sel }) });
      setShared({ ...r, url: `${window.location.origin}${r.path}` });
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  };

  return (
    <>
      <button type="button" onClick={back} className={btn}><ArrowLeft size={14} /> All kits</button>
      {err && <div className={`${card} p-4 text-sm text-red-700`}>{err}</div>}
      {!kit ? <div className={`text-sm ${muted}`}>Opening…</div> : (
        <>
          <KitBody kit={kit} sel={sel} onSwap={(slotId, sku) => setSel({ ...sel, [slotId]: sku })}
                   pictureBase={`${kitBase}/pictures`} />
          <div className={`${card} p-4 space-y-3`}>
            <div className="flex flex-wrap gap-2">
              <a className={btn} href={`${kitBase}/pdf${query}`} target="_blank" rel="noreferrer"><Download size={14} /> Kit PDF</a>
            </div>
            <div className="space-y-2" data-testid="portal-share">
              <div className="font-semibold text-sm">Share this kit with your client</div>
              <p className={`text-xs ${muted}`}>Your client sees this kit with the pieces you chose and its price, and can ask MADIO for a quotation. It counts as your referral.</p>
              <div className="flex flex-wrap gap-2">
                <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Client's name" className={`${field} flex-1 min-w-[12rem]`} maxLength={80} />
                <button type="button" onClick={share} disabled={busy || !name.trim()} className={primary}><Send size={14} /> {busy ? "Making…" : "Make the client's link"}</button>
              </div>
              {shared && <ShareLink url={shared.url} text={`Here is the furniture kit I picked for you from MADIO: ${shared.url}`} />}
            </div>
          </div>
        </>
      )}
    </>
  );
}

function ShareLink({ url, text }) {
  const [copied, setCopied] = useState(false);
  const copy = () => navigator.clipboard?.writeText(url).then(() => setCopied(true)).catch(() => {});
  return (
    <div className="rounded-lg bg-black/5 p-3 space-y-2 text-sm">
      <div className="break-all">{url}</div>
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={copy} className={btn}><Copy size={14} /> {copied ? "Copied" : "Copy link"}</button>
        <a className={btn} href={`https://wa.me/?text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer"><MessageCircle size={14} /> Send on WhatsApp</a>
      </div>
    </div>
  );
}

function KitBody({ kit, sel, onSwap, pictureBase }) {
  const c = kit.card;
  const rows = useMemo(() => Object.fromEntries((c?.rows || []).map((r) => [r.slot_id, r])), [c]);
  return (
    <>
      <div className={`${card} p-5 flex flex-wrap items-end justify-between gap-3`}>
        <div className="min-w-0">
          <div className={`text-sm ${muted}`}>{[kit.flat_type, kit.range, kit.code].filter(Boolean).join(" · ")}</div>
          <h1 className="text-xl font-semibold leading-tight">{kit.name}</h1>
          {kit.description && <p className={`text-sm ${muted} mt-1`}>{kit.description}</p>}
        </div>
        {c && (
          <div className="text-right">
            <div className="text-2xl font-semibold" data-testid="portal-price">{inrFull(c.price)}</div>
            <div className={`text-xs ${muted}`}>{c.pieces} pieces · before GST{c.band?.status && onSwap ? ` · ${BAND[c.band.status] || ""}` : ""}</div>
          </div>
        )}
      </div>
      {(kit.rooms || []).map((room) => (
        <section key={room} className={`${card} p-4 space-y-3`}>
          <h2 className="font-semibold">{room}</h2>
          {kit.slots.filter((s) => s.room === room && rows[s.id]).map((s) => {
            const r = rows[s.id];
            const p = kit.products[r.sku] || {};
            const swaps = (c?.swaps || {})[s.id] || [];
            return (
              <div key={s.id} className="flex gap-3 items-start border-t border-[var(--color-border,#eee)] pt-3 first:border-0 first:pt-0">
                {p.thumb ? <img src={p.thumb} alt="" className="w-20 h-20 object-contain bg-white rounded" />
                  : <div className="w-20 h-20 rounded bg-black/5" />}
                <div className="flex-1 min-w-0 space-y-1">
                  <div className={`text-xs ${muted}`}>{s.label}{s.qty > 1 ? ` × ${s.qty}` : ""}</div>
                  <div className="font-medium leading-tight">{p.name || r.name}</div>
                  <div className={`text-xs ${muted}`}>{[p.category, p.dimensions].filter(Boolean).join(" · ")}</div>
                  {onSwap && swaps.length > 0 && (
                    <select value={sel[s.id] || r.sku} onChange={(e) => onSwap(s.id, e.target.value)} className={`${field} text-xs py-1`}
                            aria-label={`Swap ${s.label}`}>
                      <option value={r.sku}>{p.name || r.name}</option>
                      {swaps.filter((o) => o.sku !== r.sku).map((o) => (
                        <option key={o.sku} value={o.sku}>{o.name} ({o.delta >= 0 ? "+" : "−"}{inrFull(Math.abs(o.delta))})</option>
                      ))}
                    </select>
                  )}
                  {pictureBase && p.pictures > 0 && (
                    <div className="flex flex-wrap gap-2 text-xs">
                      {Array.from({ length: Math.min(p.pictures, 6) }, (_, n) => (
                        <a key={n} className="underline" href={`${pictureBase}/${encodeURIComponent(r.sku)}/${n}`}>
                          <Download size={12} className="inline" /> Picture {n + 1}
                        </a>
                      ))}
                    </div>
                  )}
                </div>
                <div className="text-right text-sm whitespace-nowrap">{inrFull(r.amount)}</div>
              </div>
            );
          })}
        </section>
      ))}
    </>
  );
}

function ClientPage({ data, base }) {
  const [f, setF] = useState({ name: data.client_name || "", phone: "", note: "" });
  const [done, setDone] = useState(data.asked);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const ask = useCallback(async () => {
    if (busy) return;
    setBusy(true);
    setErr("");
    try {
      await getJson(`${base}/enquiry`, { method: "POST", body: JSON.stringify(f) });
      setDone(true);
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }, [base, f, busy]);
  return (
    <>
      <div className={`text-sm ${muted}`}>
        For {data.client_name}, picked by {data.architect.name}{data.architect.firm ? ` (${data.architect.firm})` : ""}
      </div>
      <KitBody kit={data.kit} sel={{}} />
      <div className={`${card} p-4 space-y-3`} data-testid="portal-enquiry">
        <a className={btn} href={`${base}/pdf`} target="_blank" rel="noreferrer"><Download size={14} /> Kit PDF</a>
        {done ? (
          <p className="text-sm font-medium">Thank you. MADIO will call you about your quotation.</p>
        ) : (
          <>
            <div className="font-semibold text-sm">Ask for a quotation</div>
            <div className="grid sm:grid-cols-2 gap-2">
              <input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Your name" className={field} maxLength={80} />
              <input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} placeholder="Mobile number" inputMode="tel" className={field} maxLength={16} />
            </div>
            <textarea value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder="Anything we should know (optional)"
                      className={`${field} w-full`} rows={2} maxLength={500} />
            {err && <p className="text-sm text-red-700">{err}</p>}
            <button type="button" onClick={ask} disabled={busy || !f.name.trim() || !f.phone.trim()} className={primary}>
              <Send size={14} /> {busy ? "Sending…" : "Ask for a quotation"}
            </button>
          </>
        )}
      </div>
    </>
  );
}
