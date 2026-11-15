import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Mic, Square, Sparkles, CheckCircle2, AlertTriangle } from "lucide-react";
import { toast } from "sonner";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import api, { formatApiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import usePicklists from "@/hooks/usePicklists";
import { todayIST } from "@/lib/format";

/**
 * Speak a lead: talk (or type / paste) a note about a customer; the browser turns the voice into text, the server
 * reads the text into a DRAFT lead (POST /voice/lead-draft: Claude when the company has set it up, plain rules
 * otherwise), the person checks and corrects it, and the lead is made through the normal POST /leads.
 * Nothing is saved until "Create lead". docs/VOICE_LEAD.md
 */
export const LANGUAGES = [["en-IN", "English"], ["hi-IN", "हिन्दी"], ["te-IN", "తెలుగు"]];
const DIVISIONS = ["Furniture", "MAP", "D&W"];
const NEEDED = ["name", "phone", "source", "reference"];
const LABELS = { name: "Name", phone: "Phone", source: "Source", reference: "Reference" };
const LANG_KEY = "voice-lead.language";

const readLang = () => { try { return localStorage.getItem(LANG_KEY) || "en-IN"; } catch { return "en-IN"; } };
const speechApi = () => (typeof window === "undefined" ? null : window.SpeechRecognition || window.webkitSpeechRecognition || null);
const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
const box = "w-full px-3 py-2 rounded-lg border bg-white text-sm";

export default function VoiceLead() {
  const { user, canDo } = useAuth();
  const { values: pick } = usePicklists();
  const [lang, setLang] = useState(readLang);
  const [listening, setListening] = useState(false);
  const [text, setText] = useState("");
  const [interim, setInterim] = useState("");
  const [reading, setReading] = useState(false);
  const [draft, setDraft] = useState(null);       // { fields, method, note }
  const [saving, setSaving] = useState(false);
  const [made, setMade] = useState(null);
  const [error, setError] = useState("");
  const [ai, setAi] = useState(null);
  const rec = useRef(null);
  const supported = !!speechApi();
  const canCreate = canDo("leads", "create");

  useEffect(() => { api.get("/voice/status").then(({ data }) => setAi(!!data.ai)).catch(() => setAi(null)); }, []);
  useEffect(() => () => { try { rec.current?.stop(); } catch { /* already stopped */ } }, []);

  const chooseLang = (v) => { setLang(v); try { localStorage.setItem(LANG_KEY, v); } catch { /* storage off */ } };

  const stop = useCallback(() => { try { rec.current?.stop(); } catch { /* already stopped */ } setListening(false); setInterim(""); }, []);
  const start = () => {
    const Rec = speechApi();
    if (!Rec) return;
    setError("");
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
      if (finals) setText((t) => `${t}${t && !/\s$/.test(t) ? " " : ""}${finals.trim()}`);
      setInterim(partial);
    };
    r.onerror = (e) => {
      setListening(false);
      setInterim("");
      if (e.error === "not-allowed" || e.error === "service-not-allowed") setError("The microphone is blocked. Allow it for this site in the browser, then try again.");
      else if (e.error !== "no-speech" && e.error !== "aborted") setError("Voice typing stopped (" + e.error + "). You can type or paste the note instead.");
    };
    r.onend = () => { setListening(false); setInterim(""); };
    rec.current = r;
    try { r.start(); setListening(true); } catch { setError("Couldn't start the microphone."); }
  };

  const readIt = async () => {
    if (!text.trim() || reading) return;
    stop();
    setReading(true);
    setError("");
    setMade(null);
    try {
      const { data } = await api.post("/voice/lead-draft", { text: text.trim(), language: lang });
      setDraft({ fields: { ...data.draft, check_with_manager: false }, method: data.method, note: data.ai_note });
    } catch (e) { setError(formatApiError(e.response?.data?.detail) || "Couldn't read the note"); }
    finally { setReading(false); }
  };

  const set = (k) => (e) => setDraft((d) => ({ ...d, fields: { ...d.fields, [k]: e?.target ? (e.target.type === "checkbox" ? e.target.checked : e.target.value) : e } }));
  const f = draft?.fields || {};
  const lacking = NEEDED.filter((k) => !String(f[k] || "").trim() && !(k === "phone" && f.check_with_manager));

  const create = async () => {
    if (saving || lacking.length) return;
    setSaving(true);
    setError("");
    try {
      const { data } = await api.post("/leads", {
        date: todayIST(), name: f.name.trim(), phone: f.check_with_manager ? "" : f.phone.trim(), phone_country_code: "+91",
        check_with_manager: !!f.check_with_manager, source: f.source, reference: f.reference.trim(), location: (f.location || "").trim(),
        division: f.division || "", divisions: f.division ? [f.division] : [], requirement: f.requirement || "",
        value: Number(f.value) || 0, follow_up_date: f.follow_up_date || "", stage: "New",
        remarks: text.trim(), assigned_to: user?.name || "", assigned_to_id: user?.id || "",
      });
      setMade(data);
      toast.success("Lead created");
    } catch (e) { setError(formatApiError(e.response?.data?.detail) || "Couldn't create the lead"); }
    finally { setSaving(false); }
  };

  const again = () => { setText(""); setInterim(""); setDraft(null); setMade(null); setError(""); };
  const need = (k) => lacking.includes(k) ? "border-[var(--danger,#b42318)]" : "border-[var(--border)]";

  return (
    <>
      <Topbar title="Speak a lead" subtitle="Say it, check it, save it" />
      <SectionTabs group="leads" />
      <div className="p-3 sm:p-6 max-w-3xl mx-auto space-y-5" data-testid="voice-lead-page">
        {!canCreate && <div className="rounded-lg border border-[var(--border)] p-4 text-sm" data-testid="voice-no-create">You can see leads, but your Role can't create them.</div>}

        {made ? (
          <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-6 text-center space-y-3" data-testid="voice-made">
            <CheckCircle2 className="mx-auto text-emerald-600" size={34} />
            <div className="text-lg font-semibold">{made.name} is now a lead</div>
            <div className="text-sm text-[var(--ink-3)]">{made.follow_up_date ? `Follow-up on ${made.follow_up_date}. ` : ""}What was said is kept in the lead's remarks.</div>
            <div className="flex justify-center gap-2">
              <Link to="/leads" className="btn-ghost text-sm">Open Leads</Link>
              <button type="button" className="btn-primary text-sm" onClick={again} data-testid="voice-again">Speak another</button>
            </div>
          </div>
        ) : (
          <>
            <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
              <div className="flex flex-wrap items-center gap-3">
                <button type="button" onClick={listening ? stop : start} disabled={!supported || !canCreate}
                        aria-pressed={listening} data-testid="voice-mic"
                        className={`inline-flex items-center gap-2 px-5 py-3 rounded-full text-sm font-semibold text-white disabled:opacity-50 ${listening ? "bg-red-600 animate-pulse" : "bg-[var(--brand)]"}`}>
                  {listening ? <><Square size={16} /> Stop</> : <><Mic size={16} /> Start speaking</>}
                </button>
                <label className="inline-flex items-center gap-2 text-sm text-[var(--ink-3)]">Language
                  <select value={lang} onChange={(e) => chooseLang(e.target.value)} disabled={listening} className="px-2 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm text-[var(--ink)]" data-testid="voice-lang">
                    {LANGUAGES.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
                  </select>
                </label>
              </div>
              {!supported && (
                <div className="flex items-start gap-2 text-sm text-amber-700" data-testid="voice-unsupported">
                  <AlertTriangle size={16} className="mt-0.5 shrink-0" />
                  Voice typing isn't available in this browser. Use Chrome or Edge, or type or paste the note below.
                </div>
              )}
              <p className="text-xs text-[var(--ink-3)]">
                Try: "Customer name is Ramesh Kumar, phone 98480 12345, wants a 3 seater sofa, budget 5 lakh, came through Instagram, call him tomorrow."
              </p>
              <div>
                <label className={lbl} htmlFor="voice-text">What was said</label>
                <textarea id="voice-text" rows={5} value={text} onChange={(e) => setText(e.target.value)} className={`${box} border-[var(--border)]`}
                          placeholder="The words appear here as you speak. You can fix or add to them." data-testid="voice-text" />
                {interim && <div className="text-xs text-[var(--ink-3)] mt-1 italic" data-testid="voice-interim">{interim}</div>}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" className="btn-primary text-sm disabled:opacity-50 inline-flex items-center gap-1.5" disabled={!text.trim() || reading || !canCreate}
                        onClick={readIt} data-testid="voice-read"><Sparkles size={14} /> {reading ? "Reading…" : "Make a lead from this"}</button>
                {text && <button type="button" className="btn-ghost text-sm" onClick={again}>Clear</button>}
              </div>
              <p className="text-[11px] text-[var(--ink-3)]" data-testid="voice-privacy">
                Your browser's speech service turns the voice into text (in Chrome that service is Google's).{" "}
                {ai === true ? "The text is then read by Claude (Anthropic) to fill the lead." : ai === false ? "The text is read on our server with simple rules; nothing else leaves it." : ""}
                {" "}Nothing is saved until you press Create lead.
              </p>
            </section>

            {error && <div role="alert" className="rounded-lg border border-red-200 bg-red-50 text-red-800 text-sm p-3" data-testid="voice-error">{error}</div>}

            {draft && (
              <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3" data-testid="voice-draft">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-heading font-semibold">Check the lead</h2>
                  <span className="text-[11px] px-2 py-0.5 rounded-full bg-[var(--brand-soft)] text-[var(--brand)]" data-testid="voice-method">
                    {draft.method === "ai" ? "Read by Claude" : "Read by simple rules"}
                  </span>
                </div>
                {draft.note && <div className="text-xs text-amber-700">Claude couldn't be used ({draft.note}); the simple reader was used instead.</div>}
                {lacking.length > 0 && <div className="text-xs text-[var(--danger,#b42318)]" data-testid="voice-lacking">Still needed: {lacking.map((k) => LABELS[k]).join(", ")}.</div>}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div><label className={lbl} htmlFor="vd-name">Name *</label>
                    <input id="vd-name" value={f.name || ""} onChange={set("name")} className={`${box} ${need("name")}`} data-testid="vd-name" /></div>
                  <div><label className={lbl} htmlFor="vd-phone">Phone *</label>
                    <input id="vd-phone" inputMode="numeric" value={f.phone || ""} onChange={set("phone")} disabled={f.check_with_manager} className={`${box} ${need("phone")}`} data-testid="vd-phone" />
                    <label className="mt-1 inline-flex items-center gap-1.5 text-[11px] text-[var(--ink-3)]">
                      <input type="checkbox" checked={!!f.check_with_manager} onChange={set("check_with_manager")} data-testid="vd-manager" /> No phone yet: check with manager</label></div>
                  <div><label className={lbl} htmlFor="vd-source">Source *</label>
                    <select id="vd-source" value={f.source || ""} onChange={set("source")} className={`${box} ${need("source")}`} data-testid="vd-source">
                      <option value="">Choose…</option>
                      {pick("lead_sources", f.source).map((s) => <option key={s} value={s}>{s}</option>)}
                    </select></div>
                  <div><label className={lbl} htmlFor="vd-ref">Reference *</label>
                    <input id="vd-ref" value={f.reference || ""} onChange={set("reference")} placeholder="Who referred them, or the campaign" className={`${box} ${need("reference")}`} data-testid="vd-reference" /></div>
                  <div><label className={lbl} htmlFor="vd-div">Division</label>
                    <select id="vd-div" value={f.division || ""} onChange={set("division")} className={`${box} border-[var(--border)]`} data-testid="vd-division">
                      <option value="">Not said</option>
                      {DIVISIONS.map((d) => <option key={d} value={d}>{d}</option>)}
                    </select></div>
                  <div><label className={lbl} htmlFor="vd-loc">Area</label>
                    <input id="vd-loc" value={f.location || ""} onChange={set("location")} className={`${box} border-[var(--border)]`} data-testid="vd-location" /></div>
                  <div className="sm:col-span-2"><label className={lbl} htmlFor="vd-req">Requirement</label>
                    <input id="vd-req" value={f.requirement || ""} onChange={set("requirement")} className={`${box} border-[var(--border)]`} data-testid="vd-requirement" /></div>
                  <div><label className={lbl} htmlFor="vd-val">Budget (₹)</label>
                    <input id="vd-val" type="number" min="0" value={f.value || ""} onChange={set("value")} className={`${box} border-[var(--border)]`} data-testid="vd-value" /></div>
                  <div><label className={lbl} htmlFor="vd-fu">Follow up on</label>
                    <input id="vd-fu" type="date" value={f.follow_up_date || ""} onChange={set("follow_up_date")} className={`${box} border-[var(--border)]`} data-testid="vd-followup" /></div>
                </div>
                <div className="flex justify-end">
                  <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={saving || lacking.length > 0 || !canCreate} onClick={create} data-testid="voice-create">
                    {saving ? "Creating…" : "Create lead"}</button>
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </>
  );
}
