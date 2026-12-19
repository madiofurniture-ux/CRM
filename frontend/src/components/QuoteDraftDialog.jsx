import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Sparkles, Mic, Square, Trash2, AlertTriangle, Camera, X, BookOpen } from "lucide-react";
import { toast } from "sonner";
import Dialog from "@/components/ui/Dialog";
import api, { formatApiError } from "@/lib/api";
import { inrFull } from "@/lib/format";
import ProductPicker from "@/components/ProductPicker";

/**
 * Draft a quotation from typed or spoken notes (docs/QUOTE_DRAFTS.md). The rep types or says what the customer wants;
 * POST /quote-drafts/read has the AI write the lines (it is never shown a price, cost or cash) and the CRM match them to
 * our own stock, finishes and typologies and price them. Nothing is saved until the rep checks the draft here and
 * presses Create, which saves through the quotation screens' own rules (POST /quote-drafts/create).
 * The microphone is the browser's own speech-to-text, as in Ask MADIO.
 * Step 2: a photo or scan of a measurement sheet or handwritten list (POST /quote-drafts/read-photo); it is read once
 * and not stored. Step 3: when the rep swaps a match (another product, finish or typology) and creates the quotation,
 * the CRM remembers those words for the next draft; such lines show "Learned".
 */
const DIVISIONS = [["Furniture", "Furniture"], ["MAP", "Madio Architectural Plasters"], ["D&W", "Doors & Windows"]];
const LANGUAGES = [["en-IN", "English"], ["hi-IN", "हिन्दी"], ["te-IN", "తెలుగు"]];
const LANG_KEY = "ask-madio.language";
const readLang = () => { try { return localStorage.getItem(LANG_KEY) || "en-IN"; } catch { return "en-IN"; } };
const speechApi = () => (typeof window === "undefined" ? null : window.SpeechRecognition || window.webkitSpeechRecognition || null);
const PLACEHOLDER = {
  Furniture: "e.g. 3 seater sofa in grey, a 6 seater dining set and 2 bedside tables",
  MAP: "e.g. living room wall 12 by 10 feet in Marmarino, bedroom wall 450 sft lime wash",
  "D&W": "e.g. two sliding windows 1500 by 1200 mm in black, bedroom, 6 mm toughened glass",
};
const PHOTO_MAX = 10 * 1024 * 1024;
// What a picked product keeps on the draft: never a landing price or supplier.
const ITEM_KEYS = ["sku", "name", "model_no", "category", "mrp", "unit", "material_finish", "available", "on_hand", "virtual", "price_tiers", "division"];
export const itemView = (item) => Object.fromEntries(ITEM_KEYS.filter((k) => k in (item || {})).map((k) => [k, item[k]]));
const NEEDS = { needs_price: "Rate needed", needs_finish: "Finish needed", needs_size: "Size needed",
  price_list: "Priced from your price list on Create" };

export function divisionOf(value) {
  const v = String(value || "").trim().toLowerCase();
  if (["map", "madio architectural plasters"].includes(v)) return "MAP";
  if (["d&w", "dw", "doors & windows", "doors and windows"].includes(v)) return "D&W";
  return "Furniture";
}

export default function QuoteDraftDialog({ onClose, lead = null, division: startDivision = "" }) {
  const nav = useNavigate();
  const [division, setDivision] = useState(divisionOf(startDivision || lead?.division || (lead?.divisions || [])[0]));
  const [text, setText] = useState("");
  const [interim, setInterim] = useState("");
  const [lang, setLang] = useState(readLang);
  const [listening, setListening] = useState(false);
  const [micError, setMicError] = useState("");
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState("");
  const [draft, setDraft] = useState(null);
  const [photo, setPhoto] = useState(null);
  const [showMemory, setShowMemory] = useState(false);
  const rec = useRef(null);
  const fileRef = useRef(null);

  useEffect(() => {
    api.get("/quote-drafts/status").then(({ data }) => setStatus(data)).catch(() => setStatus({ ai: false }));
    return () => { try { rec.current?.abort(); } catch { /* not started */ } };
  }, []);

  const choosePhoto = (file) => {
    if (fileRef.current) fileRef.current.value = "";
    if (!file) return;
    if (file.size > PHOTO_MAX) { toast.error("That photo is over 10 MB. Take it again at a lower size."); return; }
    setPhoto(file);
  };

  const read = async () => {
    if ((!text.trim() && !photo) || busy) return;
    setBusy("read");
    try {
      let data;
      if (photo) {
        const form = new FormData();
        form.append("file", photo);
        form.append("division", division);
        form.append("text", text);
        form.append("language", lang);
        ({ data } = await api.post("/quote-drafts/read-photo", form, { timeout: 180000 }));
      } else {
        ({ data } = await api.post("/quote-drafts/read", { text, division, language: lang }));
      }
      setDraft({ ...data, customer: lead?.name || data.customer || "", phone: lead?.phone || data.phone || "",
                 lead_id: lead?.id || "", customer_id: lead?.customer_id || "" });
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't read those notes");
    } finally { setBusy(""); }
  };

  const create = async () => {
    if (!draft || busy) return;
    setBusy("create");
    try {
      const { data } = await api.post("/quote-drafts/create", { draft });
      if (!data.ok) { toast.error(data.error || "The quotation wasn't saved"); return; }
      const failed = data.lines_failed || [];
      const priced = data.priced?.lines_costed;
      const learned = (data.learned || []).length;
      toast.success(`Quotation ${data.quote_no || ""} created with ${data.lines_added} line${data.lines_added === 1 ? "" : "s"}`
        + (priced ? `, ${priced} priced from the price list` : "")
        + (learned ? `. Your ${learned === 1 ? "change was" : `${learned} changes were`} remembered for the next draft` : ""));
      if (failed.length) toast.warning(`${failed.length} line${failed.length === 1 ? "" : "s"} not added: ${failed.map((f) => `${f.description} (${f.why})`).join("; ")}`);
      onClose?.();
      nav(data.link || `/quotes/ws/${data.quote_id}`);
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "The quotation wasn't saved");
    } finally { setBusy(""); }
  };

  const listen = () => {
    const Rec = speechApi();
    if (!Rec || busy) return;
    setMicError("");
    const r = new Rec();
    r.lang = lang;
    r.continuous = true;
    r.interimResults = true;
    r.onresult = (e) => {
      let finals = "", partial = "";
      for (let i = e.resultIndex; i < e.results.length; i += 1) {
        const piece = e.results[i][0]?.transcript || "";
        if (e.results[i].isFinal) finals += piece; else partial += piece;
      }
      if (finals) { setText((t) => `${t} ${finals}`.trim()); setInterim(""); } else setInterim(partial);
    };
    r.onerror = (e) => {
      setListening(false); setInterim("");
      if (e.error === "not-allowed" || e.error === "service-not-allowed") setMicError("The microphone is blocked. Allow it for this site in the browser, then try again.");
      else if (e.error !== "no-speech" && e.error !== "aborted") setMicError(`Voice typing stopped (${e.error}). You can type instead.`);
    };
    r.onend = () => { setListening(false); setInterim(""); };
    rec.current = r;
    try { r.start(); setListening(true); } catch { setMicError("Couldn't start the microphone."); }
  };
  const stop = () => { try { rec.current?.stop(); } catch { /* already stopped */ } setListening(false); };
  const chooseLang = (v) => { setLang(v); try { localStorage.setItem(LANG_KEY, v); } catch { /* private mode */ } };

  const setLine = (i, patch) => setDraft((d) => ({ ...d, lines: d.lines.map((l, j) => (j === i ? { ...l, ...patch } : l)) }));
  const dropLine = (i) => setDraft((d) => ({ ...d, lines: d.lines.filter((_, j) => j !== i) }));
  const takeItem = (i, picked) => {
    const item = itemView(picked);
    if (!item.sku) return;
    setDraft((d) => ({ ...d, lines: d.lines.map((l, j) => {
      if (j !== i) return l;
      const avail = item.available;
      const options = [item, ...(l.options || []).filter((o) => o.sku !== item.sku)];
      return { ...l, options, sku: item.sku, item_name: item.name, model_no: item.model_no || "", price_auto: true,
               mrp: Number(item.mrp) || 0, rate: Number(item.mrp) || 0, status: Number(item.mrp) ? "matched" : "needs_price", learned: false,
               stock_note: avail != null && !item.virtual && avail < (Number(l.qty) || 1) ? `Only ${Math.max(0, Math.floor(avail))} free in stock` : "" };
    }) }));
  };
  const pickItem = (i, sku) => {
    const l = draft.lines[i];
    const item = (l.options || []).find((o) => o.sku === sku);
    if (!item) { setLine(i, { sku: "", item_name: "", price_auto: false, rate: 0, mrp: 0, status: "needs_price", stock_note: "" }); return; }
    const avail = item.available;
    setLine(i, { sku: item.sku, item_name: item.name, model_no: item.model_no || "", price_auto: true, mrp: item.mrp,
                 rate: item.mrp, status: item.mrp ? "matched" : "needs_price", learned: item.sku === l.ai_pick && l.learned,
                 stock_note: avail != null && !item.virtual && avail < (Number(l.qty) || 1) ? `Only ${Math.max(0, Math.floor(avail))} free in stock` : "" });
  };

  const off = status && status.ai === false;
  const footer = draft ? (
    <>
      <button type="button" className="lx-btn" onClick={() => setDraft(null)} disabled={!!busy}>Back to notes</button>
      <button type="button" className="lx-btn lx-btn-brand" onClick={create} disabled={!!busy || !draft.lines.length || !String(draft.customer || "").trim()}
              data-testid="qd-create">{busy === "create" ? "Creating…" : "Create quotation"}</button>
    </>
  ) : (
    <button type="button" className="lx-btn lx-btn-brand" onClick={read} disabled={!!busy || (!text.trim() && !photo) || off} data-testid="qd-read">
      <Sparkles size={14} /> {busy === "read" ? "Reading…" : "Make draft"}</button>
  );

  return (
    <Dialog title="Draft a quotation from notes" onClose={onClose} footer={footer} size="xl">
      {!draft ? (
        <div className="space-y-3" data-testid="qd-notes">
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Division">
            {DIVISIONS.map(([v, label]) => (
              <button key={v} type="button" role="radio" aria-checked={division === v} onClick={() => setDivision(v)}
                      className={`lx-btn ${division === v ? "lx-btn-brand" : ""}`} data-testid={`qd-div-${v}`}>{label}</button>
            ))}
          </div>
          <label className="block text-sm font-medium" htmlFor="qd-text">What does the customer want?</label>
          <textarea id="qd-text" rows={5} value={listening && interim ? `${text} ${interim}`.trim() : text}
                    onChange={(e) => setText(e.target.value)} placeholder={PLACEHOLDER[division]} maxLength={4000}
                    className="w-full border border-[var(--color-border)] rounded-md p-2 text-sm bg-[var(--color-surface)]" data-testid="qd-text" />
          <div className="flex flex-wrap items-center gap-2">
            {speechApi() && (listening
              ? <button type="button" className="lx-btn" onClick={stop} data-testid="qd-stop"><Square size={14} /> Stop</button>
              : <button type="button" className="lx-btn" onClick={listen} disabled={!!busy} data-testid="qd-mic"><Mic size={14} /> Speak</button>)}
            <select value={lang} onChange={(e) => chooseLang(e.target.value)} aria-label="Voice language"
                    className="text-xs border border-[var(--color-border)] rounded-md px-1.5 py-1 bg-[var(--color-surface)]">
              {LANGUAGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            <button type="button" className="lx-btn" onClick={() => fileRef.current?.click()} disabled={!!busy} data-testid="qd-photo">
              <Camera size={14} /> Photo of a sheet</button>
            <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp,application/pdf" className="hidden"
                   onChange={(e) => choosePhoto(e.target.files?.[0])} data-testid="qd-photo-input" />
            {lead?.name && <span className="text-xs text-[var(--color-text-muted)]">For {lead.name}</span>}
          </div>
          {photo && (
            <div className="flex items-center gap-2 text-xs" data-testid="qd-photo-chosen">
              <Camera size={14} className="shrink-0" /><span className="truncate">{photo.name || "Photo"}</span>
              <button type="button" aria-label="Remove photo" className="p-1 rounded hover:bg-[var(--color-surface-muted)]" onClick={() => setPhoto(null)}><X size={14} /></button>
              <span className="text-[var(--color-text-muted)]">Read once to make the draft, then dropped. Not saved.</span>
            </div>
          )}
          {micError && <p className="text-xs text-[var(--color-danger,#b91c1c)]">{micError}</p>}
          {off && <p className="text-xs flex gap-1.5 text-[var(--color-text-muted)]"><AlertTriangle size={14} className="shrink-0 mt-0.5" /> Drafting is off until an administrator sets the AI key on the server.</p>}
          <p className="text-xs text-[var(--color-text-muted)]">The AI writes the lines only. Prices come from our own stock and price lists, and nothing is saved until you check the draft and press Create.</p>
          <button type="button" className="text-xs underline text-[var(--color-text-muted)] inline-flex items-center gap-1" onClick={() => setShowMemory((v) => !v)} data-testid="qd-memory-toggle">
            <BookOpen size={12} /> Words the drafts have learned</button>
          {showMemory && <LearnedWords division={division} />}
        </div>
      ) : (
        <DraftCard draft={draft} setDraft={setDraft} setLine={setLine} dropLine={dropLine} pickItem={pickItem} takeItem={takeItem} />
      )}
    </Dialog>
  );
}

/** The words reps' swaps taught the drafts for this division; an administrator can remove one. */
function LearnedWords({ division }) {
  const [rows, setRows] = useState(null);
  const [canRemove, setCanRemove] = useState(false);
  useEffect(() => {
    let live = true;
    api.get("/quote-drafts/memory", { params: { division } })
      .then(({ data }) => { if (live) { setRows(data.rows || []); setCanRemove(!!data.can_remove); } })
      .catch(() => live && setRows([]));
    return () => { live = false; };
  }, [division]);
  const remove = async (id) => {
    try { await api.delete(`/quote-drafts/memory/${id}`); setRows((r) => r.filter((x) => x.id !== id)); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't remove it"); }
  };
  if (rows === null) return <p className="text-xs text-[var(--color-text-muted)]">Loading…</p>;
  if (!rows.length) return <p className="text-xs text-[var(--color-text-muted)]" data-testid="qd-memory-empty">Nothing learned yet. When you change a match on a draft and create the quotation, the words are remembered here.</p>;
  return (
    <ul className="text-xs space-y-1 max-h-40 overflow-auto" data-testid="qd-memory">
      {rows.map((r) => (
        <li key={r.id} className="flex items-center gap-2">
          <span>“{r.term}” → <strong>{r.label || r.value}</strong></span>
          <span className="text-[var(--color-text-muted)]">{r.by}{r.count > 1 ? `, ${r.count} times` : ""}</span>
          {canRemove && <button type="button" aria-label={`Forget ${r.term}`} className="p-0.5 rounded hover:bg-[var(--color-surface-muted)]" onClick={() => remove(r.id)}><X size={12} /></button>}
        </li>
      ))}
    </ul>
  );
}

const Learned = () => (
  <span className="px-1.5 py-0.5 rounded bg-[var(--color-surface-muted)]" title="Picked by your team for these words before" data-testid="qd-learned">Learned</span>
);

function DraftCard({ draft, setDraft, setLine, dropLine, pickItem, takeItem }) {
  const div = draft.division;
  const finishes = draft.choices?.finishes || [];
  const typologies = draft.choices?.typologies || [];
  const input = "border border-[var(--color-border)] rounded-md px-2 py-1 text-sm bg-[var(--color-surface)]";
  return (
    <div className="space-y-3" data-testid="qd-draft">
      <div className="grid sm:grid-cols-2 gap-2">
        <label className="text-xs">Customer
          <input className={`${input} w-full`} value={draft.customer || ""} onChange={(e) => setDraft((d) => ({ ...d, customer: e.target.value }))} data-testid="qd-customer" />
        </label>
        <label className="text-xs">Phone
          <input className={`${input} w-full`} value={draft.phone || ""} onChange={(e) => setDraft((d) => ({ ...d, phone: e.target.value }))} />
        </label>
      </div>
      {(draft.questions || []).length > 0 && (
        <ul className="text-xs bg-[var(--color-surface-muted)] rounded-md p-2 list-disc pl-5">
          {draft.questions.map((q) => <li key={q}>{q}</li>)}
        </ul>
      )}
      {draft.note && <p className="text-xs text-[var(--color-text-muted)]">Note: {draft.note}</p>}
      {!draft.lines.length && <p className="text-sm">No lines were found in those notes. Go back and add more detail.</p>}
      <ol className="space-y-2">
        {draft.lines.map((l, i) => (
          <li key={i} className="border border-[var(--color-border)] rounded-md p-2 space-y-1.5" data-testid="qd-line">
            <div className="flex gap-2 items-start">
              <input className={`${input} flex-1`} value={l.description} aria-label="Description"
                     onChange={(e) => setLine(i, { description: e.target.value })} />
              <label className="text-xs flex items-center gap-1">{div === "MAP" && !l.w ? "Sft" : "Qty"}
                <input type="number" min="0" className={`${input} w-20`} value={l.qty}
                       onChange={(e) => setLine(i, { qty: Number(e.target.value) || 0 })} /></label>
              <button type="button" aria-label="Remove line" className="p-1.5 rounded hover:bg-[var(--color-surface-muted)]" onClick={() => dropLine(i)}><Trash2 size={14} /></button>
            </div>
            {div === "Furniture" && (
              <div className="flex flex-wrap gap-2 items-center text-xs">
                <select className={input} value={l.sku || ""} onChange={(e) => pickItem(i, e.target.value)} aria-label="Stock item">
                  {(l.options || []).map((o) => <option key={o.sku} value={o.sku}>{o.name} · {o.sku}{o.virtual ? " · made to order" : ""}</option>)}
                  <option value="">Not from stock (type a rate)</option>
                </select>
                {l.learned && <Learned />}
                {Object.entries(l.specs || {}).map(([k, v]) => <span key={k} className="text-[var(--color-text-muted)]">{k}: {v}</span>)}
                <div className="w-full sm:w-72">
                  <ProductPicker division="Furniture" filters={false} onPick={(item) => takeItem(i, item)}
                                 placeholder="Find another product…" testId={`qd-find-${i}`} />
                </div>
              </div>
            )}
            {div === "MAP" && (
              <div className="flex flex-wrap gap-2 items-center text-xs">
                <label className="flex items-center gap-1">Finish
                  <select className={input} value={(l.specs || {}).finish || ""} aria-label="Finish" data-testid="qd-finish"
                          onChange={(e) => setLine(i, { specs: { ...(l.specs || {}), finish: e.target.value }, learned: false,
                                                        // a rate read from the old finish's item no longer fits
                                                        ...(l.rate_from ? { rate: 0, rate_from: "" } : {}),
                                                        status: !e.target.value ? "needs_finish" : (l.rate_from || !l.rate ? "needs_price" : l.status) })}>
                    <option value="">Pick a finish</option>
                    {[...new Set([...finishes, ...((l.specs || {}).finish ? [l.specs.finish] : [])])].map((f) => <option key={f} value={f}>{f}</option>)}
                  </select></label>
                {l.learned && <Learned />}
                {l.w > 0 && <span>{l.w} × {l.h} ft</span>}
                {l.rate_from && <span className="text-[var(--color-text-muted)]">rate from {l.rate_from}</span>}
              </div>
            )}
            {div === "D&W" && (
              <div className="flex flex-wrap gap-2 items-center text-xs">
                <label className="flex items-center gap-1">Typology
                  <select className={input} value={l.typology || ""} aria-label="Typology" data-testid="qd-typology"
                          onChange={(e) => setLine(i, { typology: e.target.value, learned: false,
                                                        unmatched: (l.unmatched || []).filter((u) => u !== "typology") })}>
                    <option value="">Pick a typology</option>
                    {typologies.map((t) => <option key={t.code} value={t.code}>{t.code}{t.name ? ` · ${t.name}` : ""}</option>)}
                  </select></label>
                {l.learned && <Learned />}
                <label className="flex items-center gap-1">W<input type="number" className={`${input} w-20`} value={l.w || ""} onChange={(e) => setLine(i, { w: Number(e.target.value) || 0 })} /></label>
                <label className="flex items-center gap-1">H<input type="number" className={`${input} w-20`} value={l.h || ""} onChange={(e) => setLine(i, { h: Number(e.target.value) || 0 })} /> mm</label>
                {Object.entries(l.specs || {}).map(([k, v]) => <span key={k} className="text-[var(--color-text-muted)]">{k.replace("_", " ")}: {v}</span>)}
                {(l.unmatched || []).length > 0 && <span className="text-[var(--color-warning,#b45309)]">Not in Master Data: {l.unmatched.join(", ")}</span>}
              </div>
            )}
            <div className="flex flex-wrap gap-2 items-center text-xs">
              {div !== "D&W" || !draft.dw_pricing ? (
                <label className="flex items-center gap-1">Rate ₹
                  <input type="number" min="0" className={`${input} w-28`} value={l.rate || ""}
                         onChange={(e) => setLine(i, { rate: Number(e.target.value) || 0, price_auto: false, status: Number(e.target.value) ? "typed" : "needs_price" })} />
                  {l.price_auto && l.rate > 0 && <span className="text-[var(--color-text-muted)]">MRP {inrFull(l.mrp || l.rate)} (price breaks apply)</span>}
                </label>
              ) : null}
              {NEEDS[l.status] && <span className="px-1.5 py-0.5 rounded bg-[var(--color-surface-muted)]">{NEEDS[l.status]}</span>}
              {l.stock_note && <span className="text-[var(--color-warning,#b45309)]">{l.stock_note}</span>}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
