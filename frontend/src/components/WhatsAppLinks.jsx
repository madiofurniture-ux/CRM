import { useEffect, useRef, useState } from "react";
import QRCode from "qrcode";
import { toast } from "sonner";
import { Plus, Trash2, Copy, Download, Code } from "lucide-react";
import Button from "@/components/ui/Button";
import api, { formatApiError } from "@/lib/api";
import { useTenantConfig } from "@/context/TenantConfigContext";
import usePicklists from "@/hooks/usePicklists";

// Click-to-chat links and QR codes (docs/WHATSAPP.md "Chat menus, links and reports"). Each link opens WhatsApp with
// a first message typed for the customer, ending in the link's reference, so the chat and the lead made from it
// keep where they came from. A website button snippet is made from any link.

const err = (e, fallback) => formatApiError(e?.response?.data?.detail) || fallback;
const input = "w-full min-h-[38px] px-3 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";
const label = "block text-xs font-semibold text-[var(--color-text-muted)] mb-1";
let seq = 0;

function copy(text, what) {
  navigator.clipboard?.writeText(text).then(() => toast.success(`${what} copied`), () => toast.error("Could not copy"));
}

/** The website button: a small fixed WhatsApp button that opens the link. Plain HTML, no outside script. */
export function websiteSnippet(url, label = "Chat with us") {
  const safe = String(url).replace(/"/g, "&quot;");
  const text = String(label).replace(/[<>&"]/g, "");
  return `<!-- WhatsApp chat button -->
<a href="${safe}" target="_blank" rel="noopener" aria-label="${text} on WhatsApp"
   style="position:fixed;right:20px;bottom:20px;z-index:9999;display:flex;align-items:center;gap:8px;padding:12px 16px;border-radius:999px;background:#25D366;color:#fff;font:600 15px/1 system-ui,sans-serif;text-decoration:none;box-shadow:0 4px 12px rgba(0,0,0,.2)">
  <svg width="22" height="22" viewBox="0 0 32 32" fill="#fff" aria-hidden="true"><path d="M16 3a13 13 0 0 0-11.2 19.6L3 29l6.6-1.7A13 13 0 1 0 16 3zm0 23.6c-2 0-4-.6-5.7-1.6l-.4-.2-3.9 1 1-3.8-.3-.4A10.6 10.6 0 1 1 16 26.6zm5.8-7.9c-.3-.2-1.9-.9-2.2-1-.3-.1-.5-.2-.7.2l-1 1.2c-.2.2-.4.2-.7.1a8.7 8.7 0 0 1-4.3-3.8c-.3-.6.3-.5.9-1.7.1-.2 0-.4 0-.6l-1-2.4c-.3-.6-.5-.5-.7-.5h-.6c-.2 0-.6.1-.9.4-.3.3-1.2 1.2-1.2 2.9s1.2 3.4 1.4 3.6c.2.2 2.4 3.7 5.9 5.2 2.2.9 3 1 4.1.8.7-.1 1.9-.8 2.2-1.5.3-.8.3-1.4.2-1.5-.1-.2-.3-.3-.6-.4z"/></svg>
  ${text}
</a>`;
}

function Qr({ url, name }) {
  const ref = useRef(null);
  useEffect(() => { if (ref.current) QRCode.toCanvas(ref.current, url, { width: 140, margin: 1 }).catch(() => {}); }, [url]);
  const download = async () => {
    try {
      const data = await QRCode.toDataURL(url, { width: 1024, margin: 2 });
      const a = document.createElement("a");
      a.href = data; a.download = `WhatsApp QR - ${name}.png`; a.click();
    } catch { toast.error("Could not make the QR picture"); }
  };
  return (
    <div className="flex flex-col items-center gap-1">
      <canvas ref={ref} aria-label={`QR code for ${name}`} />
      <button type="button" onClick={download} className="inline-flex items-center gap-1 text-xs text-[var(--color-primary)]"><Download size={13} /> Download for print</button>
    </div>
  );
}

export default function WhatsAppLinks({ isAdmin }) {
  const { divisions } = useTenantConfig();
  const { values } = usePicklists();
  const [links, setLinks] = useState(null);
  const [busy, setBusy] = useState(false);
  const [snippetFor, setSnippetFor] = useState("");
  const [btnText, setBtnText] = useState("Chat with us");
  useEffect(() => {
    api.get("/whatsapp/links", { skipCache: true }).then(({ data }) => setLinks(data.links)).catch((e) => toast.error(err(e, "Could not load the links")));
  }, []);
  if (!links) return <p className="text-sm">Loading…</p>;
  const ro = !isAdmin;
  // A change to what the link opens hides the old address and QR until it is saved again.
  const setLink = (i, patch) => setLinks((ls) => ls.map((l, j) => (j !== i ? l
    : { ...l, ...patch, ...(("number" in patch || "text" in patch || "code" in patch) ? { url: "" } : {}) })));
  const add = () => setLinks((ls) => [...ls, { id: `new${Date.now()}${seq++}`, name: "", code: "", number: ls[0]?.number || "", text: "Hi, I'd like to know more", division: "", lead_source: "", active: true, url: "" }]);
  const save = async () => {
    setBusy(true);
    try { const { data } = await api.put("/whatsapp/links", { links }); setLinks(data.links); toast.success("Links saved"); }
    catch (e) { toast.error(err(e, "Could not save")); }
    finally { setBusy(false); }
  };
  const sources = values("lead_sources");
  return (
    <div className="space-y-4 max-w-4xl" data-testid="wa-links">
      <p className="text-sm text-[var(--color-text-muted)]">
        Put a link on the website, Instagram or Google profile, or print its QR code for the showroom, a flyer or a hoarding. When someone starts a
        chat from it, the chat and the lead show which link it came from, and the chat goes to the division you pick.
      </p>
      {links.length === 0 && <p className="text-sm">No links yet.</p>}
      {links.map((l, i) => (
        <div key={l.id} className="rounded border border-[var(--color-border)] p-3 grid grid-cols-1 md:grid-cols-[1fr_auto] gap-3">
          <div className="space-y-2">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <div><label className={label} htmlFor={`ln-name-${i}`}>Name</label><input id={`ln-name-${i}`} disabled={ro} className={input} placeholder="Website, Showroom QR" value={l.name} onChange={(e) => setLink(i, { name: e.target.value })} /></div>
              <div><label className={label} htmlFor={`ln-code-${i}`}>Reference</label><input id={`ln-code-${i}`} disabled={ro} className={input} placeholder="Made from the name" value={l.code} onChange={(e) => setLink(i, { code: e.target.value.toUpperCase() })} /></div>
              <div><label className={label} htmlFor={`ln-num-${i}`}>WhatsApp number</label><input id={`ln-num-${i}`} disabled={ro} className={input} placeholder="91 98765 43210" value={l.number} onChange={(e) => setLink(i, { number: e.target.value })} /></div>
            </div>
            <div><label className={label} htmlFor={`ln-text-${i}`}>First message (typed for the customer)</label><input id={`ln-text-${i}`} disabled={ro} className={input} value={l.text} onChange={(e) => setLink(i, { text: e.target.value })} /></div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 items-end">
              <div><label className={label} htmlFor={`ln-div-${i}`}>Division</label>
                <select id={`ln-div-${i}`} disabled={ro} className={input} value={l.division} onChange={(e) => setLink(i, { division: e.target.value })}>
                  <option value="">Any</option>{divisions.map((d) => <option key={d.id} value={d.slug}>{d.slug}</option>)}
                </select></div>
              <div><label className={label} htmlFor={`ln-src-${i}`}>Lead source</label>
                <select id={`ln-src-${i}`} disabled={ro} className={input} value={l.lead_source} onChange={(e) => setLink(i, { lead_source: e.target.value })}>
                  <option value="">WhatsApp</option>{sources.map((s) => <option key={s} value={s}>{s}</option>)}
                </select></div>
              <div className="flex items-center gap-3 text-xs">
                <label className="flex items-center gap-1"><input type="checkbox" disabled={ro} checked={l.active !== false} onChange={(e) => setLink(i, { active: e.target.checked })} /> On</label>
                {l.url && <span className="text-[var(--color-text-muted)]">{l.chats || 0} chats · {l.leads || 0} leads</span>}
                {!ro && <button type="button" aria-label="Remove link" className="ml-auto p-1 text-[var(--color-danger)]" onClick={() => setLinks((ls) => ls.filter((_, j) => j !== i))}><Trash2 size={15} /></button>}
              </div>
            </div>
            {l.url ? (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <code className="px-2 py-1 rounded bg-[var(--color-surface-2,#f5f5f5)] break-all">{l.url}</code>
                <button type="button" className="inline-flex items-center gap-1 text-[var(--color-primary)]" onClick={() => copy(l.url, "Link")}><Copy size={13} /> Copy link</button>
                <button type="button" className="inline-flex items-center gap-1 text-[var(--color-primary)]" onClick={() => setSnippetFor(snippetFor === l.id ? "" : l.id)}><Code size={13} /> Website button</button>
              </div>
            ) : <p className="text-xs text-[var(--color-text-muted)]">Save to get the link and QR code.</p>}
            {snippetFor === l.id && l.url && (
              <div className="space-y-1.5">
                <div className="flex items-center gap-2"><label className="text-xs" htmlFor={`ln-btn-${i}`}>Button words</label><input id={`ln-btn-${i}`} className={`${input} max-w-[14rem] min-h-[30px]`} value={btnText} onChange={(e) => setBtnText(e.target.value)} /></div>
                <textarea readOnly rows={6} className={`${input} py-2 font-mono text-[11px]`} value={websiteSnippet(l.url, btnText)} aria-label="Website button code" />
                <Button variant="secondary" icon={Copy} onClick={() => copy(websiteSnippet(l.url, btnText), "Button code")}>Copy the code</Button>
                <p className="text-[11px] text-[var(--color-text-muted)]">Paste it just before &lt;/body&gt; on every page of the website. It shows a green WhatsApp button in the bottom corner.</p>
              </div>
            )}
          </div>
          {l.url && <Qr url={l.url} name={l.name} />}
        </div>
      ))}
      {!ro ? (
        <div className="flex gap-2">
          <Button variant="secondary" icon={Plus} onClick={add}>Add a link</Button>
          <Button className="ml-auto" loading={busy} onClick={save} data-testid="wa-links-save">Save</Button>
        </div>
      ) : <p className="text-xs text-[var(--color-text-muted)]">Only an administrator can change the links.</p>}
    </div>
  );
}
