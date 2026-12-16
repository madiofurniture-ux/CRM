import { useEffect, useMemo, useState } from "react";
import { Link2, MessageCircle, Send, Sparkles } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import Dialog from "@/components/ui/Dialog";
import PhoneField from "@/components/PhoneField";
import { fmtDate } from "@/lib/format";
import { preferredWhatsAppMode, setPreferredWhatsAppMode, whatsappHref } from "@/lib/whatsapp";

/** wa.me digits for a number and its country code, "" when WhatsApp couldn't open it (mirrors wa_compose.wa_number). */
export function composerNumber(phone, code = "+91") {
  let d = String(phone || "").replace(/\D/g, "");
  const cc = String(code || "+91").replace(/\D/g, "") || "91";
  if (cc === "91") {
    if (d.length === 12 && d.startsWith("91")) d = d.slice(2);
    if (d.length === 11 && d.startsWith("0")) d = d.slice(1);
    return /^[6-9]\d{9}$/.test(d) ? `91${d}` : "";
  }
  if (d.startsWith(cc) && d.length > cc.length + 5) d = d.slice(cc.length);
  return d.length >= 6 && d.length <= 14 ? `${cc}${d}` : "";
}

const DRAFT_ID = "__draft";

/**
 * Send a WhatsApp message about a lead, quotation, customer or sales order from the staff member's own WhatsApp
 * (docs/WHATSAPP.md "Composer and quotation links"). Pick a ready message (filled in by the server with the
 * record's details; a quotation's carries a link that opens its PDF), edit it, check the number (type one when the
 * record has none), and "Open WhatsApp" opens the chat with the text in place. What was sent is written on the
 * record's timeline. Render it only while open.
 *
 * `initialText` (optional) opens the composer on a message another screen wrote, such as an AI follow-up draft,
 * shown first as `initialLabel`; the ready messages stay one tap away. Nothing is ever sent by the CRM itself.
 */
export default function WhatsAppComposer({ recordType, recordId, onClose, onSent, initialText = "", initialLabel = "Suggested" }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [templateId, setTemplateId] = useState("");
  const [text, setText] = useState("");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("+91");
  const [ai, setAi] = useState({ purpose: "auto", language: "en", tone: "friendly" });
  const [aiBusy, setAiBusy] = useState(false);
  const [aiResult, setAiResult] = useState(null);
  const [mode, setMode] = useState(preferredWhatsAppMode);

  useEffect(() => {
    let live = true;
    api.post("/whatsapp/compose", { record_type: recordType, record_id: recordId, origin: window.location.origin })
      .then(({ data: d }) => {
        if (!live) return;
        setPhone(d.phone || "");
        setCode(d.phone_country_code || "+91");
        const draft = String(initialText || "").trim();
        const list = draft ? [{ id: DRAFT_ID, name: initialLabel || "Suggested", filled: draft }, ...(d.templates || [])]
          : (d.templates || []);
        setData({ ...d, templates: list });
        const first = list[0];
        if (first) { setTemplateId(first.id); setText(first.filled); }
      })
      .catch((e) => live && setError(formatApiError(e?.response?.data?.detail) || "Couldn't open the composer"));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recordType, recordId]);

  const template = useMemo(() => (templateId === AI_DRAFT.id ? AI_DRAFT
    : data?.templates?.find((t) => t.id === templateId)), [data, templateId]);
  const number = composerNumber(phone, code);
  const href = number ? whatsappHref(number, text, mode) : "";
  const pickMode = (m) => { setMode(m); setPreferredWhatsAppMode(m); };

  const writeWithAi = async () => {
    setAiBusy(true);
    try {
      const { data: d } = await api.post("/whatsapp/ai-draft", {
        record_type: recordType, record_id: recordId, origin: window.location.origin, ...ai,
      });
      setText(d.text || "");
      setTemplateId(AI_DRAFT.id);
      setAiResult(d);
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't write a draft");
    } finally {
      setAiBusy(false);
    }
  };

  const pick = (id) => {
    setAiResult(null);
    setTemplateId(id);
    const t = data?.templates?.find((x) => x.id === id);
    setText(t ? t.filled : "");
  };

  const logSent = () => {
    // The browser follows the link itself (a plain <a>, so no popup blocker); this only records it.
    api.post("/whatsapp/sent", {
      record_type: recordType, record_id: recordId, phone, phone_country_code: code, text,
      template_id: template && template.id !== DRAFT_ID ? template.id : (template ? "draft" : ""),
      template_name: template?.name || "",
    }).then(() => { toast.success("Logged on the timeline"); onSent?.(); })
      .catch((e) => toast.error(formatApiError(e?.response?.data?.detail) || "WhatsApp opened, but it wasn't logged"));
    onClose();
  };

  const footer = (
    <>
      <button type="button" className="lx-btn" onClick={onClose}>Cancel</button>
      {href
        ? <a href={href} target="_blank" rel="noreferrer" className="lx-btn lx-btn-brand" onClick={logSent}
             data-testid="wa-compose-open"><Send size={14} /> Open WhatsApp</a>
        : <button type="button" className="lx-btn lx-btn-brand" disabled data-testid="wa-compose-open"><Send size={14} /> Open WhatsApp</button>}
    </>
  );

  return (
    <Dialog title="Send on WhatsApp" onClose={onClose} footer={footer} size="md">
      {error && <p className="text-sm text-[var(--color-danger)]" role="alert">{error}</p>}
      {!data && !error && <p className="text-sm text-[var(--color-text-muted)]">Preparing the message…</p>}
      {data && (
        <div className="space-y-4" data-testid="wa-composer">
          <div className="space-y-1">
            <label className="text-xs font-medium text-[var(--color-text-muted)]" htmlFor="wa-compose-phone">
              To {data.name ? <span className="text-[var(--color-text)]">{data.name}</span> : null}
            </label>
            <PhoneField id="wa-compose-phone" value={phone} code={code} onChange={setPhone} onCodeChange={setCode}
                        testId="wa-compose-phone" invalid={!!phone && !number} />
            {!data.phone && <p className="text-xs text-[var(--color-text-muted)]">No number is saved on this record. Type the customer's WhatsApp number.</p>}
            {!!phone && !number && <p className="text-xs text-[var(--color-danger)]">That doesn't look like a WhatsApp number.</p>}
          </div>

          <div className="space-y-1">
            <span className="text-xs font-medium text-[var(--color-text-muted)]">Message</span>
            <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Ready messages">
              {data.templates.map((t) => (
                <button key={t.id} type="button" role="radio" aria-checked={t.id === templateId} onClick={() => pick(t.id)}
                        className={`px-2.5 py-1 rounded-full border text-xs ${t.id === templateId
                          ? "bg-[var(--color-primary)] border-[var(--color-primary)] text-white"
                          : "border-[var(--color-border)] hover:bg-[var(--color-surface-muted)]"}`}
                        data-testid={`wa-tpl-${t.id}`}>{t.name}</button>
              ))}
            </div>
            <AiDraftBar recordType={recordType} value={ai} onChange={setAi} busy={aiBusy} onWrite={writeWithAi} />
            {aiResult && (
              <p className="text-xs mt-1 flex items-start gap-1.5 text-[var(--color-text-muted)]" data-testid="wa-ai-note">
                <Sparkles size={13} className="mt-0.5 shrink-0 text-[var(--color-primary)]" aria-hidden="true" />
                <span>
                  {aiResult.method === "ai" ? `Written by AI: ${aiResult.why}` : `${aiResult.ai_note || "A ready-made message for this situation."}`}
                  {" "}Read it and change anything before you send. It never includes landing prices or cash details.
                </span>
              </p>
            )}
            <textarea value={text} onChange={(e) => setText(e.target.value)} rows={8} aria-label="Message text"
                      className="w-full mt-2 px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm"
                      data-testid="wa-compose-text" />
          </div>

          {data.share && (
            <p className="text-xs text-[var(--color-text-muted)] flex items-start gap-1.5" data-testid="wa-compose-link">
              <Link2 size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>The link opens this quotation's PDF (version {data.share.version}) without signing in. It works until {fmtDate(data.share.expires_at)}
                {data.share.views ? `, opened ${data.share.views} time${data.share.views === 1 ? "" : "s"} so far` : ""}. You can switch it off from the quotation.</span>
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-[var(--color-text-muted)]">Open in</span>
            <div className="inline-flex rounded-full border border-[var(--color-border)] overflow-hidden" role="radiogroup" aria-label="Open in">
              {[["web", "WhatsApp Web"], ["app", "WhatsApp app"]].map(([m, label]) => (
                <button key={m} type="button" role="radio" aria-checked={mode === m} onClick={() => pickMode(m)}
                        className={`px-2.5 py-1 ${mode === m ? "bg-[var(--color-primary)] text-white" : "hover:bg-[var(--color-surface-muted)]"}`}
                        data-testid={`wa-mode-${m}`}>{label}</button>
              ))}
            </div>
          </div>
          <p className="text-xs text-[var(--color-text-muted)] flex items-start gap-1.5">
            <MessageCircle size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>WhatsApp opens with this message ready, from your own number. Nothing goes until you press send there; the CRM writes it on the timeline.</span>
          </p>
        </div>
      )}
    </Dialog>
  );
}

const AI_DRAFT = { id: "ai-draft", name: "AI draft" };

const AI_PURPOSES = {
  lead: [["auto", "Best for now"], ["follow-up", "Follow-up"], ["site-visit", "Site visit"], ["thank-you", "Thank you"]],
  quote: [["auto", "Best for now"], ["quote-nudge", "Quotation nudge"], ["site-visit", "Site visit"],
    ["thank-you", "Thank you"], ["payment", "Payment reminder"]],
  customer: [["auto", "Best for now"], ["follow-up", "Check in"], ["thank-you", "Thank you"], ["payment", "Payment reminder"]],
};
const AI_LANGUAGES = [["en", "English"], ["hi", "Hindi"], ["te", "Telugu"], ["hinglish", "Hinglish"]];
const AI_TONES = [["friendly", "Friendly"], ["formal", "Formal"], ["short", "Short"]];

/**
 * "Write with AI" (docs/AI_FOLLOW_UPS.md): drafts a follow-up from the record (stage, recent notes, the quotation and
 * whether it was opened) in the chosen language and tone. Only a draft: it lands in the message box to be edited.
 */
export function AiDraftBar({ recordType, value, onChange, busy, onWrite }) {
  const sel = "px-2 py-1 text-xs rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]";
  const set = (k) => (e) => onChange({ ...value, [k]: e.target.value });
  return (
    <div className="flex flex-wrap items-center gap-1.5 mt-2" data-testid="wa-ai-bar">
      <button type="button" className="lx-btn" onClick={onWrite} disabled={busy} data-testid="wa-ai-write">
        <Sparkles size={14} /> {busy ? "Writing…" : "Write with AI"}
      </button>
      <select value={value.purpose} onChange={set("purpose")} aria-label="What the message is for" className={sel} data-testid="wa-ai-purpose">
        {(AI_PURPOSES[recordType] || AI_PURPOSES.lead).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      <select value={value.language} onChange={set("language")} aria-label="Language" className={sel} data-testid="wa-ai-language">
        {AI_LANGUAGES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      <select value={value.tone} onChange={set("tone")} aria-label="Tone" className={sel} data-testid="wa-ai-tone">
        {AI_TONES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
    </div>
  );
}

/** The quotation links sent to a customer: when each was opened and how often, with a switch to stop one. */
export function QuoteShareLinks({ quoteId, refreshKey = 0 }) {
  const [rows, setRows] = useState(null);
  const load = () => api.get(`/quotes/${quoteId}/shares`, { skipCache: true })
    .then(({ data }) => setRows(data)).catch(() => setRows([]));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [quoteId, refreshKey]);

  const stop = (s) => api.post(`/quotes/${quoteId}/shares/${s.id}/stop`)
    .then(() => { toast.success("Link switched off"); load(); })
    .catch((e) => toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't switch the link off"));

  if (!rows || !rows.length) return null;
  const label = { active: "Working", stopped: "Switched off", expired: "Expired" };
  return (
    <div data-testid="quote-share-links">
      <h3 className="rec-section-title">Links sent to the customer</h3>
      <ul className="divide-y divide-[var(--color-border)] text-sm">
        {rows.map((s) => (
          <li key={s.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <div>Version {s.version} · <span className={s.state === "active" ? "text-[var(--color-success)]" : "text-[var(--color-text-muted)]"}>{label[s.state] || s.state}</span></div>
              <div className="text-xs text-[var(--color-text-muted)]">
                {s.views ? `Opened ${s.views} time${s.views === 1 ? "" : "s"}, last ${fmtDate(s.last_viewed_at)}` : "Not opened yet"}
                {` · made by ${s.created_by || "someone"} on ${fmtDate(s.created_at)}`}
                {s.state === "active" && s.expires_at ? ` · works until ${fmtDate(s.expires_at)}` : ""}
              </div>
            </div>
            {s.state === "active" && <button type="button" className="lx-btn" onClick={() => stop(s)} data-testid={`quote-share-stop-${s.id}`}>Switch off</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}
