import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import Dialog from "@/components/ui/Dialog";
import Button from "@/components/ui/Button";
import api, { formatApiError } from "@/lib/api";
import { fmtRelativeDateTime } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { toast } from "sonner";
import { Mail, Plus, Trash2, Ban, RefreshCw, Send, Eye, ShieldCheck, Settings, ArrowUp, ArrowDown, Image, Type, Heading, Link2, Minus, RotateCcw, Sofa } from "lucide-react";

// Email campaigns to architects, designers and builders, sent through Brevo (docs/EMAIL_CAMPAIGNS.md).
// Admin and promoters only. The email is only what is typed here plus each person's first name: no prices, landing
// prices or cash ever come from a record, and the server refuses typed words about them.

const TABS = [
  { id: "campaigns", label: "Campaigns", icon: Mail },
  { id: "optouts", label: "Unsubscribed", icon: ShieldCheck },
  { id: "settings", label: "Settings", icon: Settings },
];
const TYPES = ["Architect", "Designer", "Builder"];
const err = (e, fallback) => formatApiError(e?.response?.data?.detail) || fallback;
const input = "w-full min-h-[38px] px-3 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";
const label = "block text-xs font-semibold text-[var(--color-text-muted)] mb-1";
const STATUS = {
  draft: ["Draft", "bg-slate-100 text-slate-700"], sending: ["Sending", "bg-blue-50 text-blue-700"],
  sent: ["Sent", "bg-green-50 text-green-700"], cancelled: ["Stopped", "bg-amber-50 text-amber-800"],
  failed: ["Needs a retry", "bg-red-50 text-red-700"],
};
const SKIP_WORDS = {
  no_email: "no email", bad_email: "email looks wrong", opted_out: "unsubscribed", duplicate: "same email twice",
  not_partner: "vendors or other types", needs_permission: "customers / leads (switched off in Settings)",
  other_location: "other locations",
};

export default function EmailCampaigns() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.some((t) => t.id === params.get("tab")) ? params.get("tab") : "campaigns";
  const setTab = (id) => { const p = new URLSearchParams(params); p.set("tab", id); setParams(p, { replace: true }); };
  const [status, setStatus] = useState(null);
  const loadStatus = useCallback(async () => {
    try { const { data } = await api.get("/email/status", { skipCache: true }); setStatus(data); }
    catch (e) { toast.error(err(e, "Could not load email settings")); }
  }, []);
  useEffect(() => { loadStatus(); }, [loadStatus]);

  return (
    <>
      <Topbar title="Email Campaigns" subtitle="Emails to architects, designers and builders, sent through Brevo" />
      <SectionTabs group="leads" />
      <div className="p-4 space-y-3">
        {status && !status.connected && (
          <div className="rounded border border-amber-300 bg-amber-50 text-amber-800 text-sm px-3 py-2" data-testid="email-not-connected">
            Brevo isn't connected yet, so nothing is sent. Campaigns can be written and checked now; sending starts once the
            owner adds the Brevo key and a verified sender address.
          </div>
        )}
        {status?.connected && (
          <p className="text-xs text-[var(--color-text-muted)]">
            Sending as {status.sender?.name} &lt;{status.sender?.email}&gt; · {status.sent_today} of {status.daily_cap} emails used today
          </p>
        )}
        <div role="tablist" className="flex flex-wrap gap-1 border-b border-[var(--color-border)]">
          {TABS.map((t) => (
            <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)} data-testid={`email-tab-${t.id}`}
                    className={`inline-flex items-center gap-1.5 px-3 py-2 text-sm border-b-2 -mb-px ${tab === t.id ? "border-[var(--color-primary)] text-[var(--color-primary)] font-semibold" : "border-transparent text-[var(--color-text-muted)]"}`}>
              <t.icon size={15} /> {t.label}
            </button>
          ))}
        </div>
        {tab === "campaigns" && <Campaigns status={status} onSent={loadStatus} />}
        {tab === "optouts" && <OptOuts />}
        {tab === "settings" && <SettingsCard status={status} onSaved={setStatus} />}
      </div>
    </>
  );
}

function Badge({ s }) {
  const [text, cls] = STATUS[s] || [s, "bg-slate-100 text-slate-700"];
  return <span className={`text-xs px-2 py-0.5 rounded-full ${cls}`}>{text}</span>;
}

// ───────────────────────────── list ─────────────────────────────

function Campaigns({ status, onSent }) {
  const [rows, setRows] = useState(null);
  const [editing, setEditing] = useState(null);
  const [open, setOpen] = useState(null);
  const load = useCallback(async () => {
    try { const { data } = await api.get("/email/campaigns", { skipCache: true }); setRows(data); }
    catch (e) { toast.error(err(e, "Could not load campaigns")); setRows([]); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!rows?.some((r) => r.status === "sending")) return undefined;
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [rows, load]);

  const create = async () => {
    try {
      const { data } = await api.post("/email/campaigns", {
        name: "New campaign", subject: "", blocks: [{ type: "heading", text: "" }, { type: "text", text: "" }],
        audience: { sources: ["architects"], types: TYPES },
      });
      setEditing(data.id);
      load();
    } catch (e) { toast.error(err(e, "Could not start a campaign")); }
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-[var(--color-text-muted)]">Unsubscribed and bounced addresses are always left out. Brevo adds the unsubscribe link.</p>
        <Button icon={Plus} onClick={create} data-testid="email-new-campaign">New campaign</Button>
      </div>
      {rows === null ? <p className="text-sm">Loading…</p> : rows.length === 0 ? (
        <p className="text-sm text-[var(--color-text-muted)]">No campaigns yet.</p>
      ) : (
        <div className="divide-y divide-[var(--color-border)] rounded border border-[var(--color-border)] bg-[var(--color-surface)]">
          {rows.map((r) => (
            <button key={r.id} onClick={() => (r.status === "draft" ? setEditing(r.id) : setOpen(r.id))}
                    className="w-full text-left px-3 py-2.5 flex flex-wrap items-center gap-3 hover:bg-[var(--color-surface-2,#f7f7f7)]">
              <div className="flex-1 min-w-[200px]">
                <div className="font-semibold text-sm">{r.name}</div>
                <div className="text-xs text-[var(--color-text-muted)]">{r.subject || "No subject yet"} · {fmtRelativeDateTime(r.updated_at)}</div>
              </div>
              {r.status !== "draft" && (
                <div className="text-xs text-[var(--color-text-muted)]">
                  {r.counts?.sent || 0} sent · {r.counts?.opened || 0} opened · {r.counts?.clicked || 0} clicked
                  {r.counts?.queued ? ` · ${r.counts.queued} waiting` : ""}
                </div>
              )}
              <Badge s={r.status} />
            </button>
          ))}
        </div>
      )}
      {editing && <Editor id={editing} status={status} onClose={() => { setEditing(null); load(); }}
                          onSent={() => { setEditing(null); load(); onSent(); }} />}
      {open && <Detail id={open} onClose={() => { setOpen(null); load(); }} />}
    </div>
  );
}

// ───────────────────────────── editor ─────────────────────────────

const BLOCK_NAMES = { image: "Picture", kit: "Kit card" };

function BlockEditor({ blocks, setBlocks }) {
  const [kits, setKits] = useState(null);
  const wantsKits = blocks.some((b) => b.type === "kit");
  useEffect(() => {
    if (wantsKits && kits === null) {
      api.get("/email/kits").then(({ data }) => setKits(data || [])).catch(() => setKits([]));
    }
  }, [wantsKits, kits]);
  const set = (i, patch) => setBlocks(blocks.map((b, j) => (j === i ? { ...b, ...patch } : b)));
  const move = (i, d) => {
    const j = i + d;
    if (j < 0 || j >= blocks.length) return;
    const next = [...blocks];
    [next[i], next[j]] = [next[j], next[i]];
    setBlocks(next);
  };
  const add = (type) => setBlocks([...blocks, type === "kit"
    ? { type, kit_id: "", label: "Open this kit", note: "", show_price: false }
    : { type, text: "", url: "", label: "" }]);
  return (
    <div className="space-y-2">
      {blocks.map((b, i) => (
        <div key={i} className="rounded border border-[var(--color-border)] p-2 space-y-1.5">
          <div className="flex items-center justify-between text-xs font-semibold text-[var(--color-text-muted)]">
            <span className="capitalize">{BLOCK_NAMES[b.type] || b.type}</span>
            <span className="flex gap-1">
              <button aria-label="Move up" onClick={() => move(i, -1)}><ArrowUp size={14} /></button>
              <button aria-label="Move down" onClick={() => move(i, 1)}><ArrowDown size={14} /></button>
              <button aria-label="Remove" onClick={() => setBlocks(blocks.filter((_, j) => j !== i))}><Trash2 size={14} /></button>
            </span>
          </div>
          {b.type === "heading" && <input className={input} value={b.text || ""} placeholder="Heading" onChange={(e) => set(i, { text: e.target.value })} />}
          {b.type === "text" && <textarea className={`${input} py-2 min-h-[110px]`} value={b.text || ""} placeholder="Write the message. A blank line starts a new paragraph."
                                          onChange={(e) => set(i, { text: e.target.value })} />}
          {b.type === "image" && <>
            <input className={input} value={b.url || ""} placeholder="Picture link (https://…)" onChange={(e) => set(i, { url: e.target.value })} />
            <input className={input} value={b.alt || ""} placeholder="What the picture shows" onChange={(e) => set(i, { alt: e.target.value })} />
          </>}
          {b.type === "kit" && <>
            <select className={input} value={b.kit_id || ""} onChange={(e) => set(i, { kit_id: e.target.value })} data-testid="email-kit-pick">
              <option value="">{kits === null ? "Loading kits…" : kits.length ? "Pick a published kit" : "No published kits yet"}</option>
              {(kits || []).map((k) => (
                <option key={k.id} value={k.id}>{[k.name, k.flat_type, k.range, k.pieces ? `${k.pieces} pieces` : ""].filter(Boolean).join(" · ")}</option>
              ))}
            </select>
            <textarea className={`${input} py-2 min-h-[60px]`} value={b.note || ""} placeholder="A line about this kit (optional)"
                      onChange={(e) => set(i, { note: e.target.value })} />
            <div className="grid grid-cols-2 gap-2 items-center">
              <input className={input} value={b.label || ""} placeholder="Button words" onChange={(e) => set(i, { label: e.target.value })} />
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={!!b.show_price} onChange={(e) => set(i, { show_price: e.target.checked })} />
                Show the kit price (before GST)
              </label>
            </div>
            <p className="text-xs text-[var(--color-text-muted)]">The card shows the kit's picture, name, flat type and pieces. The button opens each architect's own portal link at this kit, so the report shows who opened it.</p>
          </>}
          {b.type === "button" && <div className="grid grid-cols-2 gap-2">
            <input className={input} value={b.label || ""} placeholder="Button words" onChange={(e) => set(i, { label: e.target.value })} />
            <input className={input} value={b.url || ""} placeholder="Link (https://…)" onChange={(e) => set(i, { url: e.target.value })} />
          </div>}
        </div>
      ))}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" icon={Heading} onClick={() => add("heading")}>Heading</Button>
        <Button size="sm" variant="secondary" icon={Type} onClick={() => add("text")}>Text</Button>
        <Button size="sm" variant="secondary" icon={Image} onClick={() => add("image")}>Picture</Button>
        <Button size="sm" variant="secondary" icon={Link2} onClick={() => add("button")}>Button</Button>
        <Button size="sm" variant="secondary" icon={Minus} onClick={() => add("divider")}>Line</Button>
        <Button size="sm" variant="secondary" icon={Sofa} onClick={() => add("kit")} data-testid="email-add-kit">Kit card</Button>
      </div>
    </div>
  );
}

function Editor({ id, status, onClose, onSent }) {
  const [c, setC] = useState(null);
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState(null);
  const [audience, setAudience] = useState(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [testTo, setTestTo] = useState("");

  useEffect(() => {
    api.get(`/email/campaigns/${id}`, { skipCache: true }).then(({ data }) => setC(data))
      .catch((e) => { toast.error(err(e, "Could not open the campaign")); onClose(); });
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (quiet) => {
    setSaving(true);
    try {
      const { data } = await api.put(`/email/campaigns/${id}`, c);
      setC(data);
      if (!quiet) toast.success("Saved");
      return data;
    } catch (e) { toast.error(err(e, "Could not save")); return null; }
    finally { setSaving(false); }
  };
  const showPreview = async () => {
    if (!(await save(true))) return;
    try { const { data } = await api.post(`/email/campaigns/${id}/preview`, {}); setPreview(data); }
    catch (e) { toast.error(err(e, "Could not build the preview")); }
  };
  const hasKits = !!c?.blocks?.some((b) => b.type === "kit");
  const checkAudience = async (aud = c.audience) => {
    try { const { data } = await api.post("/email/audience", { audience: aud, kit_cards: hasKits }); setAudience(data); }
    catch (e) { toast.error(err(e, "Could not count the audience")); }
  };
  useEffect(() => { if (c) checkAudience(c.audience); }, [c?.audience, hasKits]); // eslint-disable-line react-hooks/exhaustive-deps

  const sendTest = async () => {
    if (!(await save(true))) return;
    setBusy(true);
    try { const { data } = await api.post(`/email/campaigns/${id}/test`, testTo ? { to: testTo } : {}); toast.success(`Test sent to ${data.sent_to}`); }
    catch (e) { toast.error(err(e, "Could not send the test")); }
    finally { setBusy(false); }
  };
  const send = async () => {
    setBusy(true);
    try {
      await api.post(`/email/campaigns/${id}/send`, { confirm: true, expected_count: audience?.count, make_links: newLinks > 0 });
      toast.success("Sending started");
      onSent();
    } catch (e) { toast.error(err(e, "Could not start sending")); checkAudience(); }
    finally { setBusy(false); setConfirming(false); }
  };
  const remove = async () => {
    try { await api.delete(`/email/campaigns/${id}`); onClose(); }
    catch (e) { toast.error(err(e, "Could not delete")); }
  };

  if (!c) return null;
  const newLinks = (hasKits && audience?.portal_links?.missing) || 0;
  const aud = c.audience || {};
  const setAud = (patch) => setC({ ...c, audience: { ...aud, ...patch } });
  const toggle = (list, v) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const sources = aud.sources || ["architects"];

  return (
    <Dialog title={c.name || "Campaign"} size="xl" drawer onClose={() => { save(true); onClose(); }}
            footer={<>
              <Button variant="danger-outline" icon={Trash2} onClick={remove}>Delete draft</Button>
              <Button variant="secondary" icon={Eye} onClick={showPreview}>Preview</Button>
              <Button variant="secondary" loading={saving} onClick={() => save(false)}>Save</Button>
              <Button icon={Send} disabled={!status?.connected || !audience?.count} onClick={async () => { if (await save(true)) setConfirming(true); }}
                      data-testid="email-send">Send…</Button>
            </>}>
      <div className="space-y-4">
        <div className="grid sm:grid-cols-2 gap-3">
          <div><label className={label}>Campaign name (only you see this)</label>
            <input className={input} value={c.name} onChange={(e) => setC({ ...c, name: e.target.value })} /></div>
          <div><label className={label}>Subject</label>
            <input className={input} value={c.subject} onChange={(e) => setC({ ...c, subject: e.target.value })} data-testid="email-subject" /></div>
          <div className="sm:col-span-2"><label className={label}>Preview line (shown after the subject in the inbox)</label>
            <input className={input} value={c.preview_text || ""} onChange={(e) => setC({ ...c, preview_text: e.target.value })} /></div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={c.show_greeting !== false} onChange={(e) => setC({ ...c, show_greeting: e.target.checked })} />
            Start with "{c.greeting || "Dear"} [first name],"
          </label>
        </div>

        <div>
          <div className={label}>Email</div>
          <BlockEditor blocks={c.blocks || []} setBlocks={(blocks) => setC({ ...c, blocks })} />
          {c.problems?.length > 0 && (
            <ul className="mt-2 text-xs text-red-700 list-disc pl-4">{c.problems.map((p) => <li key={p}>{p}</li>)}</ul>
          )}
        </div>

        <div className="rounded border border-[var(--color-border)] p-3 space-y-2">
          <div className={label}>Who gets it</div>
          <div className="flex flex-wrap gap-3 text-sm">
            {[["architects", "Architects & partners"], ["customers", "Customers"], ["leads", "Leads"]].map(([s, l]) => (
              <label key={s} className="flex items-center gap-1.5">
                <input type="checkbox" checked={sources.includes(s)} onChange={() => setAud({ sources: toggle(sources, s) })} /> {l}
              </label>
            ))}
          </div>
          {sources.includes("architects") && (
            <div className="flex flex-wrap gap-3 text-sm">
              {TYPES.map((t) => (
                <label key={t} className="flex items-center gap-1.5">
                  <input type="checkbox" checked={(aud.types || TYPES).includes(t)} onChange={() => setAud({ types: toggle(aud.types || TYPES, t) })} /> {t}s
                </label>
              ))}
            </div>
          )}
          <div><label className={label}>Only these areas (comma separated, blank for all)</label>
            <input className={input} value={(aud.locations || []).join(", ")} placeholder="Kondapur, Gachibowli"
                   onChange={(e) => setAud({ locations: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} /></div>
          {audience && (
            <div className="text-sm">
              <b data-testid="email-audience-count">{audience.count}</b> people will get it.
              {Object.entries(audience.skipped || {}).filter(([, n]) => n).length > 0 && (
                <span className="text-[var(--color-text-muted)]"> Left out: {Object.entries(audience.skipped).filter(([, n]) => n)
                  .map(([k, n]) => `${n} ${SKIP_WORDS[k] || k}`).join(", ")}.</span>
              )}
              {audience.sample?.length > 0 && (
                <div className="text-xs text-[var(--color-text-muted)] mt-1">For example: {audience.sample.map((s) => s.firm ? `${s.name} (${s.firm})` : s.name).join(", ")}</div>
              )}
            </div>
          )}
        </div>

        <div className="rounded border border-[var(--color-border)] p-3 space-y-2">
          <div className={label}>Send yourself a test first</div>
          <div className="flex gap-2">
            <input className={input} value={testTo} placeholder="Your CRM email, or type another" onChange={(e) => setTestTo(e.target.value)} />
            <Button variant="secondary" loading={busy} disabled={!status?.connected} onClick={sendTest}>Send test</Button>
          </div>
        </div>
      </div>

      {preview && (
        <Dialog title="Preview" size="lg" onClose={() => setPreview(null)}>
          {preview.problems?.length > 0 && <p className="text-xs text-red-700 mb-2">{preview.problems.join(" ")}</p>}
          <iframe title="Email preview" sandbox="" srcDoc={preview.html} className="w-full h-[70vh] border rounded" />
        </Dialog>
      )}
      {confirming && (
        <Dialog title="Send this campaign?" onClose={() => setConfirming(false)}
                footer={<><Button variant="secondary" onClick={() => setConfirming(false)}>Not yet</Button>
                  <Button loading={busy} icon={Send} onClick={send} data-testid="email-send-confirm">Send to {audience?.count} people</Button></>}>
          <p className="text-sm">
            "{c.subject}" goes to <b>{audience?.count}</b> people from {status?.sender?.email}. Once Brevo has it, it can't be called back.
            {audience?.count > (status?.daily_cap || 300) - (status?.sent_today || 0) &&
              " Today's limit is less than that, so the rest go out over the next days on their own."}
          </p>
          {newLinks > 0 && (
            <p className="text-sm mt-2" data-testid="email-new-links">
              {newLinks} of them don't have a portal link yet. Sending makes a {90}-day portal link for each, with the usual 10% referral share, the same as making one on the architect's page. You can switch any of them off there.
            </p>
          )}
        </Dialog>
      )}
    </Dialog>
  );
}

// ───────────────────────────── a sent campaign ─────────────────────────────

function Detail({ id, onClose }) {
  const [c, setC] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try { const { data } = await api.get(`/email/campaigns/${id}`, { skipCache: true }); setC(data); }
    catch (e) { toast.error(err(e, "Could not open the campaign")); onClose(); }
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  const act = async (path, done) => {
    setBusy(true);
    try { await api.post(`/email/campaigns/${id}/${path}`, {}); toast.success(done); load(); }
    catch (e) { toast.error(err(e, "That didn't work")); }
    finally { setBusy(false); }
  };
  if (!c) return null;
  const k = c.counts || {};
  const t = c.brevo_totals;
  return (
    <Dialog title={c.name} size="xl" drawer onClose={onClose}
            footer={<>
              {["sending", "failed"].includes(c.status) && <Button variant="danger-outline" icon={Ban} loading={busy} onClick={() => act("cancel", "Stopped")}>Stop the rest</Button>}
              {c.status === "failed" && <Button icon={RotateCcw} loading={busy} onClick={() => act("retry", "Trying again")}>Try again</Button>}
              <Button variant="secondary" icon={RefreshCw} loading={busy} onClick={() => act("refresh", "Totals read from Brevo")}>Read Brevo totals</Button>
            </>}>
      <div className="space-y-3 text-sm">
        <div className="flex items-center gap-2"><Badge s={c.status} /><span className="text-[var(--color-text-muted)]">{c.subject}</span></div>
        {c.last_error && <p className="text-red-700">{c.last_error}</p>}
        {c.waiting_note && <p className="text-amber-800">{c.waiting_note}</p>}
        <div className="grid grid-cols-3 sm:grid-cols-6 gap-2">
          {[["People", k.total], ["Sent", k.sent], ["Opened", k.opened], ["Clicked", k.clicked], ["Bounced", k.bounced], ["Unsubscribed", k.unsubscribed]].map(([l, n]) => (
            <div key={l} className="rounded border border-[var(--color-border)] p-2"><div className="text-lg font-semibold">{n || 0}</div><div className="text-xs text-[var(--color-text-muted)]">{l}</div></div>
          ))}
        </div>
        {t && <p className="text-xs text-[var(--color-text-muted)]">Brevo's own totals: {t.delivered} delivered, {t.opened} opened, {t.clicked} clicked, {t.unsubscribed} unsubscribed.</p>}
        <div className="max-h-[50vh] overflow-auto rounded border border-[var(--color-border)]">
          <table className="w-full text-xs">
            <thead><tr className="text-left text-[var(--color-text-muted)]"><th className="p-2">Name</th><th className="p-2">Email</th><th className="p-2">Status</th></tr></thead>
            <tbody>
              {(c.recipients || []).map((r) => (
                <tr key={r.email} className="border-t border-[var(--color-border)]">
                  <td className="p-2">{r.name}{r.firm ? ` · ${r.firm}` : ""}</td><td className="p-2">{r.email}</td>
                  <td className="p-2 capitalize">{(r.status || "").replace("_", " ")}{r.error ? ` (${r.error})` : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </Dialog>
  );
}

// ───────────────────────────── opt-outs and settings ─────────────────────────────

function OptOuts() {
  const [rows, setRows] = useState(null);
  const [email, setEmail] = useState("");
  const load = useCallback(async () => {
    try { const { data } = await api.get("/email/optouts", { skipCache: true }); setRows(data); }
    catch (e) { toast.error(err(e, "Could not load the list")); setRows([]); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const change = async (address, out) => {
    try { await api.post("/email/optouts", { email: address, out }); setEmail(""); load(); }
    catch (e) { toast.error(err(e, "Could not change the list")); }
  };
  return (
    <div className="space-y-3">
      <p className="text-sm text-[var(--color-text-muted)]">
        People who unsubscribed, marked an email as spam, or whose address bounced. They are left out of every campaign.
        Taking someone off here doesn't lift Brevo's own block: they have to subscribe again themselves.
      </p>
      <div className="flex gap-2 max-w-md">
        <input className={input} value={email} placeholder="Add an address someone asked to stop" onChange={(e) => setEmail(e.target.value)} />
        <Button variant="secondary" onClick={() => change(email, true)} disabled={!email}>Add</Button>
      </div>
      {rows === null ? <p className="text-sm">Loading…</p> : rows.length === 0 ? <p className="text-sm text-[var(--color-text-muted)]">Nobody yet.</p> : (
        <div className="divide-y divide-[var(--color-border)] rounded border border-[var(--color-border)] bg-[var(--color-surface)]">
          {rows.map((r) => (
            <div key={r.email} className="px-3 py-2 flex items-center gap-3 text-sm">
              <span className="flex-1">{r.email}</span>
              <span className="text-xs text-[var(--color-text-muted)]">{(r.source || "").replace("brevo_", "")} · {fmtRelativeDateTime(r.created_at)}</span>
              <Button size="sm" variant="secondary" onClick={() => change(r.email, false)}>Remove</Button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function SettingsCard({ status, onSaved }) {
  const { user } = useAuth();
  const [f, setF] = useState(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (status) setF({ daily_cap: status.daily_cap, allow_customers: status.allow_customers, footer_address: status.footer_address, company: status.company });
  }, [status]);
  if (!f) return null;
  const canEdit = user?.role === "admin";
  const save = async () => {
    setSaving(true);
    try { const { data } = await api.put("/email/settings", f); onSaved(data); toast.success("Saved"); }
    catch (e) { toast.error(err(e, "Could not save")); }
    finally { setSaving(false); }
  };
  return (
    <div className="max-w-xl space-y-3 text-sm">
      <div className="rounded border border-[var(--color-border)] p-3 space-y-1">
        <div className="font-semibold">Brevo</div>
        <p>{status?.connected ? `Connected. Sending as ${status.sender?.name} <${status.sender?.email}>.` : "Not connected yet."}</p>
        <p className="text-[var(--color-text-muted)]">
          {status?.events_connected ? "Opens, clicks and unsubscribes come back from Brevo." : "Opens and clicks come back once Brevo's events are pointed at the CRM (see the set-up note)."}
        </p>
      </div>
      <div><label className={label}>Emails a day (Brevo's free plan allows 300)</label>
        <input type="number" min="1" className={input} disabled={!canEdit} value={f.daily_cap} onChange={(e) => setF({ ...f, daily_cap: Number(e.target.value) })} /></div>
      <div><label className={label}>Company name in the footer</label>
        <input className={input} disabled={!canEdit} value={f.company} onChange={(e) => setF({ ...f, company: e.target.value })} /></div>
      <div><label className={label}>Postal address in the footer</label>
        <input className={input} disabled={!canEdit} value={f.footer_address} placeholder="Showroom address" onChange={(e) => setF({ ...f, footer_address: e.target.value })} /></div>
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-1" disabled={!canEdit} checked={f.allow_customers} onChange={(e) => setF({ ...f, allow_customers: e.target.checked })} />
        <span>Allow campaigns to customers and leads too. Leave this off until you are sure they agreed to get offers by email.</span>
      </label>
      {canEdit ? <Button loading={saving} onClick={save}>Save</Button> : <p className="text-xs text-[var(--color-text-muted)]">Only the admin can change these.</p>}
    </div>
  );
}
