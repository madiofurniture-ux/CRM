import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Mic, Square, Send, Bot, User as UserIcon, AlertTriangle } from "lucide-react";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import api, { formatApiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { todayIST } from "@/lib/format";

/**
 * Lead assistant: a chat that gathers a lead the way a colleague would (asks for what is missing, understands typed or
 * spoken replies, confirms before saving) and answers "find a lead" and "my follow-ups today". Each turn goes to
 * POST /assistant/chat with the lead so far; the assistant never saves anything: when the person confirms, the lead is
 * made here through the normal POST /leads. The microphone is the browser's own speech-to-text. docs/LEAD_ASSISTANT.md
 */
export const LANGUAGES = [["en-IN", "English"], ["hi-IN", "हिन्दी"], ["te-IN", "తెలుగు"]];
const LANG_KEY = "lead-assistant.language";
const readLang = () => { try { return localStorage.getItem(LANG_KEY) || "en-IN"; } catch { return "en-IN"; } };
const speechApi = () => (typeof window === "undefined" ? null : window.SpeechRecognition || window.webkitSpeechRecognition || null);
const FRESH = { draft: {}, asking: "", stage: "collecting", extra_done: false };

export default function LeadAssistant() {
  const { user, canDo } = useAuth();
  const canCreate = canDo("leads", "create");
  const first = String(user?.name || "").split(" ")[0];
  const [lang, setLang] = useState(readLang);
  const [messages, setMessages] = useState(() => [{
    id: 0, from: "bot", quick: ["New lead", "My follow-ups today", "Help"],
    text: `Hi${first ? ` ${first}` : ""}! I'm your lead assistant. Tell me about a customer, by typing or with the microphone, and I'll ask for anything that's missing. You can also say "find Ramesh" or "my follow-ups today".`,
  }]);
  const [input, setInput] = useState("");
  const [interim, setInterim] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [micError, setMicError] = useState("");
  const [ai, setAi] = useState(null);
  const state = useRef({ ...FRESH });
  const rec = useRef(null);
  const end = useRef(null);
  const nextId = useRef(1);
  const supported = !!speechApi();

  useEffect(() => { api.get("/voice/status").then(({ data }) => setAi(!!data.ai)).catch(() => setAi(null)); }, []);
  useEffect(() => { end.current?.scrollIntoView?.({ behavior: "smooth", block: "end" }); }, [messages, busy]);
  useEffect(() => () => { try { rec.current?.abort(); } catch { /* already stopped */ } }, []);

  const push = useCallback((m) => setMessages((all) => [...all, { id: nextId.current++, ...m }]), []);
  const chooseLang = (v) => { setLang(v); try { localStorage.setItem(LANG_KEY, v); } catch { /* storage off */ } };

  const makeLead = async (draft) => {
    const d = draft || {};
    try {
      const { data } = await api.post("/leads", {
        date: todayIST(), name: d.name, phone: d.check_with_manager && !d.phone ? "" : d.phone, phone_country_code: "+91",
        check_with_manager: !!d.check_with_manager, source: d.source, reference: d.reference, location: d.location || "",
        division: d.division || "", divisions: d.division ? [d.division] : [], requirement: d.requirement || "",
        value: Number(d.value) || 0, follow_up_date: d.follow_up_date || "", stage: "New",
        remarks: "Added through the lead assistant.", assigned_to: user?.name || "", assigned_to_id: user?.id || "",
        confirm_new_lead: true,     // the assistant already said when the number has an open lead: this is a new enquiry
      });
      state.current = { ...FRESH };
      push({ from: "bot", done: data, text: `Done: ${data.name} is now a lead${data.follow_up_date ? `, with a follow-up on ${data.follow_up_date}` : ""}.`, quick: ["New lead", "My follow-ups today"] });
    } catch (e) {
      state.current = { ...state.current, stage: "confirming", asking: "change" };
      push({ from: "bot", text: `I couldn't save it: ${formatApiError(e.response?.data?.detail) || "something went wrong"}. Tell me what to change, or say "cancel".`, quick: ["Cancel"] });
    }
  };

  const send = async (raw) => {
    const text = String(raw ?? input).trim();
    if (!text || busy) return;
    setInput("");
    setInterim("");
    push({ from: "user", text });
    setBusy(true);
    try {
      const { data } = await api.post("/assistant/chat", { message: text, ...state.current, language: lang });
      state.current = { draft: data.draft || {}, asking: data.asking || "", stage: data.stage || "collecting", extra_done: !!data.extra_done };
      push({ from: "bot", text: data.reply, quick: data.quick || [], cards: data.cards || [] });
      if (data.create) await makeLead(data.draft);
    } catch (e) {
      push({ from: "bot", text: `Sorry, I couldn't do that: ${formatApiError(e.response?.data?.detail) || "the server did not answer"}. Try again in a moment.` });
    } finally { setBusy(false); }
  };

  const stopListening = useCallback(() => { try { rec.current?.stop(); } catch { /* already stopped */ } setListening(false); }, []);
  const listen = () => {
    const Rec = speechApi();
    if (!Rec || busy) return;
    setMicError("");
    const r = new Rec();
    r.lang = lang;
    r.continuous = false;
    r.interimResults = true;
    let heard = "";
    r.onresult = (e) => {
      let finals = "", partial = "";
      for (let i = e.resultIndex; i < e.results.length; i += 1) {
        const piece = e.results[i][0]?.transcript || "";
        if (e.results[i].isFinal) finals += piece; else partial += piece;
      }
      if (finals) { heard = `${heard} ${finals}`.trim(); setInput(heard); setInterim(""); } else setInterim(partial);
    };
    r.onerror = (e) => {
      setListening(false);
      setInterim("");
      if (e.error === "not-allowed" || e.error === "service-not-allowed") setMicError("The microphone is blocked. Allow it for this site in the browser, then try again.");
      else if (e.error !== "no-speech" && e.error !== "aborted") setMicError(`Voice typing stopped (${e.error}). You can type instead.`);
    };
    r.onend = () => { setListening(false); setInterim(""); if (heard) { send(heard); } };
    rec.current = r;
    try { r.start(); setListening(true); } catch { setMicError("Couldn't start the microphone."); }
  };

  const last = messages[messages.length - 1];
  return (
    <>
      <Topbar title="Lead assistant" subtitle="Talk or type: I'll ask for what's missing" />
      <SectionTabs group="leads" />
      <div className="p-3 sm:p-6 max-w-3xl mx-auto" data-testid="lead-assistant-page">
        <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] flex flex-col" style={{ minHeight: "60vh" }}>
          <div className="flex-1 overflow-y-auto p-4 space-y-3" role="log" aria-live="polite" aria-label="Conversation" data-testid="chat-log" style={{ maxHeight: "62vh" }}>
            {messages.map((m) => (
              <div key={m.id} className={`flex gap-2 ${m.from === "user" ? "justify-end" : ""}`} data-testid={`msg-${m.from}`}>
                {m.from === "bot" && <span className="shrink-0 w-7 h-7 rounded-full bg-[var(--brand-soft)] text-[var(--brand)] grid place-items-center"><Bot size={15} aria-hidden /></span>}
                <div className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-sm whitespace-pre-line ${m.from === "user" ? "bg-[var(--brand)] text-white rounded-br-sm" : "bg-[var(--surface-2)] rounded-bl-sm"}`}>
                  {m.text}
                  {(m.cards || []).map((c) => (
                    <div key={c.id} className="mt-2 rounded-lg border border-[var(--border)] bg-white text-[var(--ink)] p-2.5 text-xs" data-testid="chat-card">
                      <div className="font-semibold text-sm">{c.name}</div>
                      <div className="text-[var(--ink-3)]">{[c.phone, c.stage, c.division, c.assigned_to && `Owner: ${c.assigned_to}`, c.follow_up_date && `Follow-up: ${c.follow_up_date}`].filter(Boolean).join(" · ")}</div>
                    </div>
                  ))}
                  {m.done && <div className="mt-2"><Link to="/leads" className="underline text-xs" data-testid="chat-open-leads">Open Leads</Link></div>}
                </div>
                {m.from === "user" && <span className="shrink-0 w-7 h-7 rounded-full bg-[var(--surface-2)] grid place-items-center"><UserIcon size={15} aria-hidden /></span>}
              </div>
            ))}
            {busy && <div className="text-xs text-[var(--ink-3)] pl-9" data-testid="chat-typing">Thinking…</div>}
            <div ref={end} />
          </div>

          {last?.from === "bot" && (last.quick || []).length > 0 && !busy && (
            <div className="px-4 pb-2 flex flex-wrap gap-2" data-testid="chat-quick">
              {last.quick.map((q) => (
                <button key={q} type="button" onClick={() => send(q)} className="px-3 py-1.5 rounded-full border border-[var(--brand)] text-[var(--brand)] text-xs font-semibold hover:bg-[var(--brand-soft)]">{q}</button>
              ))}
            </div>
          )}

          <form className="border-t border-[var(--border)] p-3 flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
            <button type="button" onClick={listening ? stopListening : listen} disabled={!supported || busy || !canCreate} aria-pressed={listening} aria-label={listening ? "Stop listening" : "Speak"}
                    className={`shrink-0 w-10 h-10 rounded-full grid place-items-center text-white disabled:opacity-40 ${listening ? "bg-red-600 animate-pulse" : "bg-[var(--brand)]"}`} data-testid="chat-mic">
              {listening ? <Square size={16} /> : <Mic size={16} />}
            </button>
            <input value={interim && !input ? interim : input} onChange={(e) => setInput(e.target.value)} placeholder={listening ? "Listening…" : "Type your message, or press the microphone"}
                   className="flex-1 min-w-0 px-3 py-2.5 rounded-xl border border-[var(--border)] bg-white text-sm" aria-label="Message" data-testid="chat-input" />
            <button type="submit" disabled={!input.trim() || busy} aria-label="Send" className="shrink-0 w-10 h-10 rounded-full bg-[var(--brand)] text-white grid place-items-center disabled:opacity-40" data-testid="chat-send"><Send size={16} /></button>
          </form>
        </div>

        <div className="mt-3 space-y-1.5 text-xs text-[var(--ink-3)]">
          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex items-center gap-1.5">Speaking in
              <select value={lang} onChange={(e) => chooseLang(e.target.value)} disabled={listening} className="px-2 py-1 rounded-lg border border-[var(--border)] bg-white text-[var(--ink)]" data-testid="chat-lang">
                {LANGUAGES.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
              </select></label>
            {!supported && <span className="inline-flex items-center gap-1 text-amber-700" data-testid="chat-unsupported"><AlertTriangle size={13} /> Voice typing isn't available in this browser (use Chrome or Edge). You can type.</span>}
            {micError && <span role="alert" className="text-red-700" data-testid="chat-mic-error">{micError}</span>}
            {!canCreate && <span data-testid="chat-no-create">Your Role can't create leads, so I can only look things up.</span>}
          </div>
          <p data-testid="chat-privacy">
            Your browser's speech service turns the voice into text (in Chrome that service is Google's).{" "}
            {ai === true ? "Messages about a customer are read by Claude (Anthropic) to fill in the lead." : ai === false ? "Messages are read on our server with simple rules; nothing else leaves it." : ""}
            {" "}I only save a lead after you say yes.
          </p>
        </div>
      </div>
    </>
  );
}
