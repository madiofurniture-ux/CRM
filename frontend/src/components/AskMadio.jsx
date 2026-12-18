import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link, useLocation } from "react-router-dom";
import { Sparkles, X, Mic, Square, Send, Check, Ban, ExternalLink, AlertTriangle } from "lucide-react";
import api, { formatApiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

/**
 * Ask MADIO: the text and voice assistant on every screen (docs/ASK_MADIO.md). Opened from the sparkle button in the
 * top bar. Questions go to POST /assistant/ask, which reads the CRM as the signed-in person (their Role's limits, and
 * no landing price, cost, margin or cash for anyone but the admin and promoters). It never saves by itself: a record
 * to add or change comes back as a card the person checks, edits and confirms, and only then POST /assistant/apply
 * saves it through that screen's own rules. Nothing is ever deleted. The microphone is the browser's own
 * speech-to-text (Chrome sends the audio to Google); typed text and the CRM data it needs go to the AI (Anthropic).
 */
const LANGUAGES = [["en-IN", "English"], ["hi-IN", "हिन्दी"], ["te-IN", "తెలుగు"]];
const LANG_KEY = "ask-madio.language";
const readLang = () => { try { return localStorage.getItem(LANG_KEY) || "en-IN"; } catch { return "en-IN"; } };
const speechApi = () => (typeof window === "undefined" ? null : window.SpeechRecognition || window.webkitSpeechRecognition || null);

const ENTITY = { lead: "Lead", visitor: "Walk-in", task: "Follow-up task", call: "Call log", customer: "Customer",
  stock_item: "Stock item", quote: "Quotation", sales_order: "Sales order", architect: "Architect", invoice: "Invoice" };
const LABEL = { name: "Name", phone: "Phone", source: "Source", reference: "Reference", location: "Location",
  division: "Division", requirement: "Requirement", value: "Value (₹)", follow_up_date: "Follow-up", stage: "Stage",
  remarks: "Remarks", email: "Email", priority: "Priority", next_action: "Next step", assigned_to: "Owner",
  address: "Address", title: "Task", due_date: "Due", due_time: "Time", notes: "Notes", category: "Category",
  date: "Date", attend_person: "Attended by", customer_type: "Customer type", visit_type: "Visit type",
  call_type: "Call type", outcome: "Outcome", callback_date: "Call back on", company: "Company", gstin: "GSTIN",
  sku: "SKU", qty: "Quantity", mrp: "MRP (₹)", unit: "Unit", hsn: "HSN", gst_pct: "GST %", lost_reason: "Lost reason",
  status: "Status", done: "Done", linked_entity_name: "For" };

// Other buttons (the phone bottom bar's Ask MADIO tab) open this same panel through one window event,
// so there is only ever one panel, with one conversation, whichever button was tapped.
export const ASK_MADIO_OPEN = "ask-madio:open";
export const openAskMadio = () => { if (typeof window !== "undefined") window.dispatchEvent(new Event(ASK_MADIO_OPEN)); };

export default function AskMadio({ className = "lx-icon-btn" }) {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const first = String(user?.name || "").split(" ")[0];
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [interim, setInterim] = useState("");
  const [busy, setBusy] = useState(false);
  const [lang, setLang] = useState(readLang);
  const [listening, setListening] = useState(false);
  const [micError, setMicError] = useState("");
  const rec = useRef(null);
  const end = useRef(null);
  const box = useRef(null);
  const nextId = useRef(1);
  const supported = !!speechApi();

  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(ASK_MADIO_OPEN, show);
    return () => window.removeEventListener(ASK_MADIO_OPEN, show);
  }, []);
  useEffect(() => {
    if (!open) return undefined;
    api.get("/assistant/ask/status", { skipCache: true }).then(({ data }) => setStatus(data)).catch(() => setStatus({ ai: null }));
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("keydown", onKey);
    setTimeout(() => box.current?.focus?.(), 50);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  // On phones the keyboard covers the bottom of the screen, so size the panel to the part
  // that is still visible (iPhone Safari reports it through visualViewport).
  const [view, setView] = useState(null);
  useEffect(() => {
    const vv = typeof window !== "undefined" ? window.visualViewport : null;
    if (!open || !vv) return undefined;
    const fit = () => setView({ height: vv.height, top: vv.offsetTop });
    fit();
    vv.addEventListener("resize", fit);
    vv.addEventListener("scroll", fit);
    return () => { vv.removeEventListener("resize", fit); vv.removeEventListener("scroll", fit); };
  }, [open]);
  useEffect(() => { end.current?.scrollIntoView?.({ behavior: "smooth", block: "end" }); }, [messages, busy]);
  useEffect(() => () => { try { rec.current?.abort(); } catch { /* already stopped */ } }, []);

  const push = useCallback((m) => setMessages((all) => [...all, { id: nextId.current++, ...m }]), []);
  const patch = (id, change) => setMessages((all) => all.map((m) => (m.id === id ? { ...m, ...change } : m)));
  const chooseLang = (v) => { setLang(v); try { localStorage.setItem(LANG_KEY, v); } catch { /* storage off */ } };

  const send = async (raw) => {
    const text = String(raw ?? input).trim();
    if (!text || busy) return;
    setInput("");
    setInterim("");
    const history = messages.filter((m) => m.text && !m.local).slice(-10).map((m) => ({ from: m.from, text: m.text }));
    push({ from: "user", text });
    setBusy(true);
    try {
      const { data } = await api.post("/assistant/ask", { message: text, history, page: pathname, language: lang });
      push({ from: "bot", text: data.reply, cards: data.cards || [],
        actions: (data.actions || []).map((a) => ({ ...a, state: "open", edit: { ...a.fields } })) });
    } catch (e) {
      const why = e.response ? (e.response.data?.detail ? formatApiError(e.response.data.detail) : `the server had a problem (${e.response.status})`)
        : "the server didn't answer, it may be waking up";
      push({ from: "bot", local: true, text: `Sorry, I couldn't answer that: ${String(why).replace(/\.+$/, "")}. Try again in a minute.` });
    } finally { setBusy(false); }
  };

  const confirm = async (msgId, action, force = false) => {
    const fields = Object.fromEntries(Object.entries(action.edit || {}).map(([k, v]) => [k, typeof action.fields[k] === "number" ? Number(v) || 0 : v]));
    const update = (change) => setMessages((all) => all.map((m) => (m.id !== msgId ? m : {
      ...m, actions: m.actions.map((a) => (a.key === action.key ? { ...a, ...change } : a)) })));
    update({ state: "saving", error: "" });
    try {
      const { data } = await api.post("/assistant/apply", { action: { entity: action.entity, op: action.op, id: action.id, fields }, confirm_new_lead: force });
      if (data.ok) update({ state: "saved", card: data.card });
      else update({ state: "open", error: data.error || "It wasn't saved.", canForce: !!data.can_force });
    } catch (e) {
      update({ state: "open", error: formatApiError(e.response?.data?.detail) || "It wasn't saved." });
    }
  };
  const cancel = (msgId, key) => setMessages((all) => all.map((m) => (m.id !== msgId ? m : {
    ...m, actions: m.actions.map((a) => (a.key === key ? { ...a, state: "cancelled" } : a)) })));
  const editField = (msgId, key, field, value) => setMessages((all) => all.map((m) => (m.id !== msgId ? m : {
    ...m, actions: m.actions.map((a) => (a.key === key ? { ...a, edit: { ...a.edit, [field]: value } } : a)) })));

  // Phones (iPhone Safari above all) often keep words as "partial" and never mark them final,
  // and sometimes never fire onend at all, which left the mic stuck on "Listening…".
  // So: keep the last partial words, stop after a quiet spell, and finish ourselves if the
  // browser never says it has ended.
  const sendRef = useRef(null);
  sendRef.current = send;
  const finishRef = useRef(null);
  const listen = () => {
    const Rec = speechApi();
    if (!Rec || busy) return;
    setMicError("");
    let r;
    try { r = new Rec(); } catch { setMicError("Couldn't start the microphone. You can type, or use your keyboard's mic."); return; }
    r.lang = lang;
    r.continuous = false;
    r.interimResults = true;
    let heard = "", partial = "", done = false, failed = false, quiet = null, cap = null;
    const finish = () => {
      if (done) return;
      done = true;
      clearTimeout(quiet); clearTimeout(cap);
      try { r.abort(); } catch { /* already stopped */ }
      setListening(false);
      setInterim("");
      const said = `${heard} ${partial}`.trim();
      if (said) sendRef.current?.(said);
      else if (!failed) setMicError("I didn't catch anything. Try again, or tap the box and use your keyboard's mic.");
    };
    const wait = (ms) => { clearTimeout(quiet); quiet = setTimeout(() => { try { r.stop(); } catch { /* ignore */ } setTimeout(finish, 1500); }, ms); };
    r.onresult = (e) => {
      let finals = "", part = "";
      for (let i = e.resultIndex; i < e.results.length; i += 1) {
        const piece = e.results[i][0]?.transcript || "";
        if (e.results[i].isFinal) finals += piece; else part += piece;
      }
      if (finals) { heard = `${heard} ${finals}`.trim(); partial = ""; } else partial = part.trim();
      setInput(`${heard} ${partial}`.trim());
      setInterim(partial);
      wait(2500);
    };
    r.onerror = (e) => {
      failed = e.error !== "no-speech" && e.error !== "aborted";
      if (e.error === "not-allowed" || e.error === "service-not-allowed") setMicError("The microphone is blocked. Allow it for this site in the browser, then try again.");
      else if (e.error === "language-not-supported") setMicError("This phone can't do voice typing in that language here. Pick English, or use your keyboard's mic.");
      else if (failed) setMicError(`Voice typing stopped (${e.error}). You can type, or use your keyboard's mic.`);
      finish();
    };
    r.onend = finish;
    rec.current = r;
    finishRef.current = finish;
    try { r.start(); setListening(true); } catch { setMicError("Couldn't start the microphone. You can type, or use your keyboard's mic."); return; }
    wait(8000);
    cap = setTimeout(() => { try { r.stop(); } catch { /* ignore */ } setTimeout(finish, 1500); }, 30000);
  };
  const stop = () => {
    try { rec.current?.stop(); } catch { /* already stopped */ }
    const finish = finishRef.current;
    setTimeout(() => finish?.(), 1500);
  };
  useEffect(() => () => { try { rec.current?.abort(); } catch { /* ignore */ } }, []);

  const off = status && status.ai === false;
  const suggestions = status?.suggestions || [];

  return (
    <>
      <button type="button" className={className} aria-label="Ask MADIO" title="Ask MADIO: type or talk to the CRM"
              onClick={() => setOpen(true)} data-testid="ask-madio-btn">
        <Sparkles size={18} />
      </button>
      {open && createPortal(
        // Rendered on the page body: inside the sticky header it was stuck under the phone's
        // bottom tab bar and other bars, which hid the box you type in.
        <div className="fixed inset-x-0 top-0 h-[100dvh] z-[1000]" style={view ? { height: view.height, top: view.top } : undefined} data-testid="ask-madio">
          <div className="absolute inset-0 bg-black/30" onClick={() => setOpen(false)} aria-hidden="true" />
          <aside role="dialog" aria-label="Ask MADIO" aria-modal="true"
                 className="absolute right-0 top-0 h-full w-full sm:w-[420px] bg-[var(--color-surface)] text-[var(--color-text)] shadow-2xl flex flex-col border-l border-[var(--color-border)]">
            <header className="flex items-center gap-2 px-4 py-3 border-b border-[var(--color-border)]" style={{ paddingTop: "max(0.75rem, env(safe-area-inset-top))" }}>
              <span className="w-8 h-8 rounded-full bg-[var(--color-primary-soft)] text-[var(--color-primary-hover)] grid place-items-center"><Sparkles size={16} /></span>
              <div className="flex-1 min-w-0">
                <div className="font-semibold text-sm">Ask MADIO</div>
                <div className="text-xs text-[var(--color-text-muted)] truncate">Ask, add or update by typing or talking</div>
              </div>
              <select value={lang} onChange={(e) => chooseLang(e.target.value)} aria-label="Voice language"
                      className="text-base sm:text-xs border border-[var(--color-border)] rounded-md px-1.5 py-1 bg-[var(--color-surface)]" data-testid="ask-madio-lang">
                {LANGUAGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
              <button type="button" onClick={() => setOpen(false)} aria-label="Close" className="w-9 h-9 grid place-items-center rounded-md hover:bg-[var(--color-surface-muted)]"><X size={18} /></button>
            </header>

            <div className="flex-1 overflow-y-auto p-4 space-y-3" role="log" aria-live="polite" data-testid="ask-madio-log">
              {messages.length === 0 && (
                <div className="space-y-3">
                  <p className="text-sm">Hi{first ? ` ${first}` : ""}! Ask me about leads, walk-ins, quotations, orders, stock, tasks or money due, or tell me what to add or change. I'll show you a card to check before anything is saved.</p>
                  {off && <p className="text-xs flex gap-1.5 text-[var(--color-text-muted)]"><AlertTriangle size={14} className="shrink-0 mt-0.5" /> Ask MADIO is off until an administrator sets the AI key on the server. The <Link to="/leads/assistant" className="underline" onClick={() => setOpen(false)}>Lead assistant</Link> still works.</p>}
                  <div className="flex flex-wrap gap-2">
                    {suggestions.map((s) => (
                      <button key={s} type="button" onClick={() => (s.includes("98xx") ? setInput(s.replace(/:.*/, ": ")) : send(s))} disabled={busy || off}
                              className="text-xs rounded-full border border-[var(--color-border)] px-3 py-1.5 hover:bg-[var(--color-surface-muted)] disabled:opacity-50">{s}</button>
                    ))}
                  </div>
                </div>
              )}
              {messages.map((m) => (
                <div key={m.id} className={`flex ${m.from === "user" ? "justify-end" : ""}`} data-testid={`ask-msg-${m.from}`}>
                  <div className={`max-w-[92%] rounded-2xl px-3.5 py-2.5 text-sm whitespace-pre-line ${m.from === "user" ? "bg-[var(--color-primary)] text-white rounded-br-sm" : "bg-[var(--color-surface-muted)] rounded-bl-sm"}`}>
                    {m.text}
                    {(m.cards || []).length > 0 && (
                      <div className="mt-2 space-y-1.5">
                        {m.cards.map((c) => (
                          <Link key={`${c.entity}-${c.id}`} to={c.link} onClick={() => setOpen(false)}
                                className="flex items-center gap-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-2 text-xs hover:border-[var(--color-primary)]" data-testid="ask-card">
                            <span className="flex-1 min-w-0">
                              <span className="block font-semibold text-sm truncate">{c.title}</span>
                              <span className="block text-[var(--color-text-muted)] truncate">{[ENTITY[c.entity], c.subtitle].filter(Boolean).join(" · ")}</span>
                            </span>
                            <ExternalLink size={13} className="shrink-0 text-[var(--color-text-muted)]" />
                          </Link>
                        ))}
                      </div>
                    )}
                    {(m.actions || []).map((a) => (
                      <ActionCard key={a.key} a={a} onEdit={(f, v) => editField(m.id, a.key, f, v)} onConfirm={(force) => confirm(m.id, a, force)}
                                  onCancel={() => cancel(m.id, a.key)} onOpen={() => setOpen(false)} />
                    ))}
                  </div>
                </div>
              ))}
              {busy && <div className="text-xs text-[var(--color-text-muted)]" data-testid="ask-madio-busy">Looking it up…</div>}
              <div ref={end} />
            </div>

            <footer className="border-t border-[var(--color-border)] p-3 space-y-2" style={{ paddingBottom: "max(0.75rem, env(safe-area-inset-bottom))" }}>
              {micError && <div className="text-xs text-red-600">{micError}</div>}
              {listening && <div className="text-xs text-[var(--color-text-muted)]">Listening… {interim}</div>}
              <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
                <textarea ref={box} rows={1} value={input} onChange={(e) => setInput(e.target.value)} disabled={off}
                          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
                          placeholder={off ? "Ask MADIO is off" : "Type a question or an update…"}
                          className="flex-1 resize-none rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-base sm:text-sm max-h-32 focus:outline-none focus:border-[var(--color-primary)]"
                          data-testid="ask-madio-input" />
                {supported && (
                  <button type="button" onClick={listening ? stop : listen} disabled={busy || off} aria-label={listening ? "Stop listening" : "Speak"}
                          className={`w-10 h-10 grid place-items-center rounded-lg border ${listening ? "bg-red-50 border-red-300 text-red-600" : "border-[var(--color-border)] hover:bg-[var(--color-surface-muted)]"} disabled:opacity-50`}
                          data-testid="ask-madio-mic">
                    {listening ? <Square size={16} /> : <Mic size={17} />}
                  </button>
                )}
                <button type="submit" disabled={busy || off || !input.trim()} aria-label="Send"
                        className="w-10 h-10 grid place-items-center rounded-lg bg-[var(--color-primary)] text-white disabled:opacity-50" data-testid="ask-madio-send">
                  <Send size={16} />
                </button>
              </form>
              <p className="text-[11px] leading-snug text-[var(--color-text-muted)]">
                Answers use only what your Role can see. Voice typing is done by your browser (Chrome uses Google); questions go to the AI. Nothing is saved until you press Confirm, and nothing is ever deleted.
              </p>
            </footer>
          </aside>
        </div>,
        document.body,
      )}
    </>
  );
}

function ActionCard({ a, onEdit, onConfirm, onCancel, onOpen }) {
  const verb = a.op === "create" ? "Add" : "Change";
  const what = `${verb} ${(ENTITY[a.entity] || a.entity).toLowerCase()}${a.title ? `: ${a.title}` : ""}`;
  if (a.state === "saved") {
    return (
      <div className="mt-2 rounded-lg border border-green-300 bg-green-50 text-green-900 px-3 py-2 text-xs flex items-center gap-2" data-testid="ask-action-saved">
        <Check size={14} /> <span className="flex-1">Saved: {what}</span>
        {a.card?.link && <Link to={a.card.link} onClick={onOpen} className="underline">Open</Link>}
      </div>
    );
  }
  if (a.state === "cancelled") return <div className="mt-2 text-xs text-[var(--color-text-muted)]">Not saved: {what}</div>;
  return (
    <div className="mt-2 rounded-lg border border-[var(--color-primary)] bg-[var(--color-surface)] text-[var(--color-text)] p-3 text-xs space-y-2" data-testid="ask-action">
      <div className="font-semibold text-sm">{what}</div>
      {a.summary && <div className="text-[var(--color-text-muted)]">{a.summary}</div>}
      <div className="grid grid-cols-[auto,1fr] gap-x-2 gap-y-1.5 items-center">
        {Object.keys(a.fields).map((f) => (
          <label key={f} className="contents">
            <span className="text-[var(--color-text-muted)]">{LABEL[f] || f}</span>
            {typeof a.fields[f] === "boolean" ? (
              <input type="checkbox" checked={!!a.edit[f]} onChange={(e) => onEdit(f, e.target.checked)} className="justify-self-start" />
            ) : (
              <span className="flex items-center gap-1.5 min-w-0">
                {a.before && a.before[f] !== undefined && a.before[f] !== "" && String(a.before[f]) !== String(a.edit[f]) && (
                  <span className="line-through text-[var(--color-text-muted)] truncate max-w-[40%]">{String(a.before[f])}</span>
                )}
                <input value={a.edit[f] ?? ""} onChange={(e) => onEdit(f, e.target.value)}
                       className="flex-1 min-w-0 rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1" />
              </span>
            )}
          </label>
        ))}
      </div>
      {a.error && <div className="text-red-600">{a.error}</div>}
      <div className="flex gap-2 pt-1">
        <button type="button" onClick={() => onConfirm(false)} disabled={a.state === "saving"}
                className="inline-flex items-center gap-1 rounded-md bg-[var(--color-primary)] text-white px-3 py-1.5 disabled:opacity-60" data-testid="ask-action-confirm">
          <Check size={13} /> {a.state === "saving" ? "Saving…" : "Confirm"}
        </button>
        {a.canForce && (
          <button type="button" onClick={() => onConfirm(true)} disabled={a.state === "saving"}
                  className="rounded-md border border-[var(--color-border)] px-3 py-1.5">It's a new enquiry, save it</button>
        )}
        <button type="button" onClick={onCancel} className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] px-3 py-1.5" data-testid="ask-action-cancel">
          <Ban size={13} /> Cancel
        </button>
      </div>
    </div>
  );
}
