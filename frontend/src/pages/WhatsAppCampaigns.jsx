import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import StaffPicker from "@/components/StaffPicker";
import Dialog from "@/components/ui/Dialog";
import Button from "@/components/ui/Button";
import api, { formatApiError } from "@/lib/api";
import { fmtRelativeDateTime } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import useWorkflow from "@/hooks/useWorkflow";
import usePicklists from "@/hooks/usePicklists";
import { toast } from "sonner";
import { Megaphone, RefreshCw, Plus, Trash2, Ban, Repeat, Bot, FileText, UserX, UserPlus, Users, Route as RouteIcon, ShieldCheck, QrCode, BarChart3 } from "lucide-react";
import WhatsAppMenuEditor from "@/components/WhatsAppMenuEditor";
import WhatsAppLinks from "@/components/WhatsAppLinks";
import WhatsAppReports from "@/components/WhatsAppReports";

// WhatsApp campaigns (docs/WHATSAPP.md "Templates, broadcasts and auto-replies"): Meta-approved template messages,
// broadcasts to a list of leads / customers / chats with delivery and read figures, auto-replies, and the opt-out list.

const TABS = [
  { id: "broadcasts", label: "Broadcasts", icon: Megaphone },
  { id: "templates", label: "Templates", icon: FileText },
  { id: "auto", label: "Auto-replies", icon: Bot },
  { id: "leads", label: "Leads from WhatsApp", icon: UserPlus },
  { id: "team", label: "Team inbox", icon: Users },
  { id: "journeys", label: "Follow-ups", icon: RouteIcon },
  { id: "optouts", label: "Consent", icon: ShieldCheck },
  { id: "links", label: "Links & QR", icon: QrCode },
  { id: "reports", label: "Reports", icon: BarChart3 },
];

const err = (e, fallback) => formatApiError(e?.response?.data?.detail) || fallback;
const input = "w-full min-h-[38px] px-3 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";
const label = "block text-xs font-semibold text-[var(--color-text-muted)] mb-1";

const STATUS_TONE = {
  APPROVED: "won", PENDING: "working", REJECTED: "lost", PAUSED: "hold", DISABLED: "lost",
  DELETED: "hold", sending: "working", scheduled: "proposal", sent: "won", cancelled: "hold", failed: "lost",
};
const STATUS_WORD = {
  APPROVED: "Approved", PENDING: "Waiting for Meta", REJECTED: "Rejected", PAUSED: "Paused", DISABLED: "Disabled",
  DELETED: "Deleted", sending: "Sending", scheduled: "Scheduled", sent: "Sent", cancelled: "Stopped", failed: "Not sent",
};
function Pill({ status }) {
  return <span className={`tone-pill tone-pill--${STATUS_TONE[status] || "hold"}`}>{STATUS_WORD[status] || status}</span>;
}

/** The template's text with each {{n}} shown as what fills it. */
function previewText(tpl, values) {
  if (!tpl) return "";
  return String(tpl.body || "").replace(/\{\{\s*(\d+)\s*\}\}/g, (m, n) => values?.[Number(n) - 1] || m);
}

function Funnel({ stats }) {
  const s = stats || {};
  const cells = [
    ["People", s.total], ["Sent", s.sent], ["Delivered", s.delivered, s.delivered_pct],
    ["Read", s.read, s.read_pct], ["Replied", s.replied, s.replied_pct], ["Failed", s.failed],
  ];
  return (
    <div className="grid grid-cols-3 sm:grid-cols-6 gap-2">
      {cells.map(([k, v, pct]) => (
        <div key={k} className="rounded border border-[var(--color-border)] px-2 py-1.5">
          <div className="text-[11px] text-[var(--color-text-muted)]">{k}</div>
          <div className="font-semibold tabular-nums">{v ?? 0}{pct != null && <span className="text-xs font-normal text-[var(--color-text-muted)]"> · {pct}%</span>}</div>
        </div>
      ))}
    </div>
  );
}

export default function WhatsAppCampaigns() {
  const { user, canDo } = useAuth();
  const isAdmin = user?.role === "admin";
  const canEdit = canDo("whatsapp", "edit");
  const [params, setParams] = useSearchParams();
  const tab = TABS.some((t) => t.id === params.get("tab")) ? params.get("tab") : "broadcasts";
  const setTab = (id) => { const p = new URLSearchParams(params); p.set("tab", id); setParams(p, { replace: true }); };

  const [tplData, setTplData] = useState(null);
  const loadTemplates = useCallback(async () => {
    try { const { data } = await api.get("/whatsapp/wa-templates", { skipCache: true }); setTplData(data); }
    catch (e) { toast.error(err(e, "Could not load the templates")); }
  }, []);
  useEffect(() => { loadTemplates(); }, [loadTemplates]);

  return (
    <>
      <Topbar title="WhatsApp Campaigns" subtitle="Templates, broadcasts, auto-replies, chat links and reports" />
      <SectionTabs group="whatsapp" />
      <div className="p-4 sm:p-6 space-y-4" data-testid="wa-campaigns-page">
        {tplData && !tplData.connected && (
          <div className="rounded border border-amber-300 bg-amber-50 text-amber-800 text-sm px-3 py-2">
            WhatsApp isn't connected to Meta yet, so nothing is sent. Everything here can be set up now and starts working
            once the owner adds the Meta details (see the WhatsApp set-up guide).
          </div>
        )}
        <div role="tablist" className="flex flex-wrap gap-1 border-b border-[var(--color-border)]">
          {TABS.map((t) => (
            <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)} data-testid={`wa-tab-${t.id}`}
                    className={`inline-flex items-center gap-1.5 px-3 py-2 text-sm border-b-2 -mb-px ${tab === t.id ? "border-[var(--color-primary)] text-[var(--color-primary)] font-semibold" : "border-transparent text-[var(--color-text-muted)]"}`}>
              <t.icon size={15} /> {t.label}
            </button>
          ))}
        </div>
        {tab === "broadcasts" && <Broadcasts templates={tplData?.templates || []} sources={tplData?.sources || {}} canEdit={canEdit} />}
        {tab === "templates" && <Templates data={tplData} reload={loadTemplates} setData={setTplData} isAdmin={isAdmin} />}
        {tab === "auto" && <AutoReplies isAdmin={isAdmin} />}
        {tab === "leads" && <LeadCapture isAdmin={isAdmin} />}
        {tab === "team" && <TeamInbox isAdmin={isAdmin} />}
        {tab === "journeys" && <Journeys isAdmin={isAdmin} />}
        {tab === "optouts" && <><Consent canEdit={canEdit} isAdmin={isAdmin} /><OptOuts canEdit={canEdit} /></>}
        {tab === "links" && <WhatsAppLinks isAdmin={isAdmin} />}
        {tab === "reports" && <WhatsAppReports />}
      </div>
    </>
  );
}

// ───────────────────────────── Broadcasts ─────────────────────────────

function Broadcasts({ templates, sources, canEdit }) {
  const [rows, setRows] = useState(null);
  const [making, setMaking] = useState(null);   // null | {} | {audience preset}
  const [open, setOpen] = useState(null);
  const load = useCallback(async () => {
    try { const { data } = await api.get("/whatsapp/broadcasts", { skipCache: true }); setRows(data); }
    catch (e) { toast.error(err(e, "Could not load broadcasts")); setRows([]); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!rows?.some((r) => r.status === "sending")) return undefined;
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [rows, load]);

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-[var(--color-text-muted)]">One approved template to many people. Opted-out numbers are always left out.</p>
        {canEdit && <Button icon={Plus} onClick={() => setMaking({})} data-testid="wa-new-broadcast">New broadcast</Button>}
      </div>
      {rows === null ? <p className="text-sm">Loading…</p> : rows.length === 0 ? (
        <div className="rounded border border-dashed border-[var(--color-border)] p-6 text-center text-sm text-[var(--color-text-muted)]">
          No broadcasts yet. Pick an approved template and a list of leads, customers or chats to send your first one.
        </div>
      ) : (
        <div className="overflow-x-auto rounded border border-[var(--color-border)]">
          <table className="w-full text-sm">
            <thead className="bg-[var(--color-surface-muted)] text-left text-xs text-[var(--color-text-muted)]">
              <tr><th className="px-3 py-2">Name</th><th className="px-3 py-2">Template</th><th className="px-3 py-2">Status</th>
                <th className="px-3 py-2 text-right">People</th><th className="px-3 py-2 text-right">Delivered</th>
                <th className="px-3 py-2 text-right">Read</th><th className="px-3 py-2 text-right">Replied</th><th className="px-3 py-2">When</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-[var(--color-border)] hover:bg-[var(--color-surface-muted)] cursor-pointer" onClick={() => setOpen(r.id)}>
                  <td className="px-3 py-2 font-medium text-[var(--color-primary)]">{r.name}</td>
                  <td className="px-3 py-2">{r.template_name}</td>
                  <td className="px-3 py-2"><Pill status={r.status} /></td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.stats?.total}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.stats?.delivered} <span className="text-xs text-[var(--color-text-muted)]">{r.stats?.delivered_pct}%</span></td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.stats?.read} <span className="text-xs text-[var(--color-text-muted)]">{r.stats?.read_pct}%</span></td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.stats?.replied}</td>
                  <td className="px-3 py-2 text-xs">{r.status === "scheduled" ? `Sends ${fmtRelativeDateTime(r.send_at)}` : fmtRelativeDateTime(r.started_at || r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {making && <NewBroadcast templates={templates} sources={sources} preset={making}
                               onClose={() => setMaking(null)} onDone={() => { setMaking(null); load(); }} />}
      {open && <BroadcastDetail id={open} canEdit={canEdit} onClose={() => setOpen(null)} onChanged={load}
                                onRetarget={(b, who) => { setOpen(null); setMaking({ audience: { source: "broadcast", broadcast_id: b.id, who }, name: `${b.name} (again)`, template_id: b.template_id }); }} />}
    </div>
  );
}

const SOURCE_LABEL = { leads: "Leads", customers: "Customers", conversations: "WhatsApp chats", numbers: "Numbers I paste", broadcast: "An earlier broadcast" };
const WHO_LABEL = { not_read: "who didn't read it", not_replied: "who didn't reply", failed: "whose message failed" };

function NewBroadcast({ templates, sources, preset, onClose, onDone }) {
  const { divisions } = useTenantConfig();
  const { stages } = useWorkflow("lead");
  const { values } = usePicklists();
  const usable = templates.filter((t) => t.usable);
  const [name, setName] = useState(preset.name || "");
  const [templateId, setTemplateId] = useState(preset.template_id || usable[0]?.id || "");
  const [audience, setAudience] = useState({ source: "leads", division: "", stages: [], lead_source: "", assigned_to: "", tag: "", status: "", date_from: "", date_to: "", numbers: "", ...(preset.audience || {}) });
  const [mapping, setMapping] = useState([]);
  const [when, setWhen] = useState("now");
  const [sendAt, setSendAt] = useState("");
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const tpl = usable.find((t) => t.id === templateId);

  useEffect(() => {
    const n = tpl?.params || 0;
    setMapping((m) => Array.from({ length: n }, (_, i) => m[i] || { source: i === 0 ? "first_name" : "text", text: "" }));
  }, [tpl]);

  const setA = (k, v) => { setAudience((a) => ({ ...a, [k]: v })); setPreview(null); };
  const check = async () => {
    try { const { data } = await api.post("/whatsapp/broadcasts/audience", audience); setPreview(data); }
    catch (e) { toast.error(err(e, "Could not count this audience")); }
  };
  useEffect(() => { const t = setTimeout(check, 400); return () => clearTimeout(t); }, [audience]); // eslint-disable-line react-hooks/exhaustive-deps

  const sample = mapping.map((m) => (m.source === "text" ? m.text : `[${sources[m.source] || m.source}]`));
  const submit = async () => {
    if (!name.trim()) { toast.error("Give the broadcast a name"); return; }
    if (!tpl) { toast.error("Pick an approved template"); return; }
    if (when === "later" && !sendAt) { toast.error("Pick when to send it"); return; }
    setBusy(true);
    try {
      await api.post("/whatsapp/broadcasts", {
        name, template_id: tpl.id, mapping, audience,
        send_at: when === "later" ? new Date(sendAt).toISOString() : "",
      });
      toast.success(when === "later" ? "Broadcast scheduled" : "Broadcast is being sent");
      onDone();
    } catch (e) { toast.error(err(e, "Could not start the broadcast")); }
    finally { setBusy(false); }
  };

  return (
    <Dialog title="New broadcast" size="xl" onClose={onClose}
            footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
              <Button loading={busy} onClick={submit} disabled={!preview?.count || preview?.too_many} data-testid="wa-broadcast-send">
                {when === "later" ? "Schedule" : `Send to ${preview?.count ?? "…"}`}</Button></>}>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="space-y-3">
          <div><label className={label} htmlFor="bc-name">Name</label>
            <input id="bc-name" className={input} value={name} onChange={(e) => setName(e.target.value)} placeholder="Diwali offer – Furniture leads" /></div>
          <div><label className={label} htmlFor="bc-tpl">Template</label>
            {usable.length === 0 ? <p className="text-sm text-[var(--color-text-muted)]">No approved templates yet. Add one on the Templates tab; Meta usually approves within minutes.</p> : (
              <select id="bc-tpl" className={input} value={templateId} onChange={(e) => setTemplateId(e.target.value)}>
                {usable.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.language}, {t.category?.toLowerCase()})</option>)}
              </select>)}
          </div>
          {mapping.map((m, i) => (
            <div key={i} className="grid grid-cols-[3rem_1fr_1fr] gap-2 items-center">
              <span className="text-xs font-mono">{`{{${i + 1}}}`}</span>
              <select className={input} aria-label={`What fills field ${i + 1}`} value={m.source}
                      onChange={(e) => setMapping((all) => all.map((x, j) => (j === i ? { ...x, source: e.target.value } : x)))}>
                {Object.entries(sources).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <input className={input} aria-label={`Text for field ${i + 1}`} value={m.text}
                     placeholder={m.source === "text" ? "Text" : "If they have none"}
                     onChange={(e) => setMapping((all) => all.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} />
            </div>
          ))}
          {tpl && (
            <div className="rounded-lg bg-[#e7fbe6] p-3 text-sm whitespace-pre-wrap" aria-label="Message preview">
              {tpl.header_text && <div className="font-semibold mb-1">{tpl.header_text}</div>}
              {previewText(tpl, sample)}
              {tpl.footer && <div className="text-xs text-[var(--color-text-muted)] mt-1">{tpl.footer}</div>}
              {(tpl.buttons || []).map((b, i) => <div key={i} className="mt-1 text-center text-[var(--color-primary)] text-xs border-t border-black/10 pt-1">{b.text}</div>)}
            </div>
          )}
          <fieldset className="space-y-1">
            <legend className={label}>When</legend>
            <label className="flex items-center gap-2 text-sm"><input type="radio" checked={when === "now"} onChange={() => setWhen("now")} /> Send now</label>
            <label className="flex items-center gap-2 text-sm"><input type="radio" checked={when === "later"} onChange={() => setWhen("later")} /> Schedule</label>
            {when === "later" && <input type="datetime-local" className={input} value={sendAt} onChange={(e) => setSendAt(e.target.value)} aria-label="Send at" />}
          </fieldset>
        </div>

        <div className="space-y-3">
          <div><label className={label} htmlFor="bc-src">Send to</label>
            <select id="bc-src" className={input} value={audience.source} onChange={(e) => setA("source", e.target.value)}>
              {Object.entries(SOURCE_LABEL).filter(([k]) => k !== "broadcast" || audience.source === "broadcast").map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            {audience.source === "broadcast" && <p className="text-xs mt-1 text-[var(--color-text-muted)]">Everyone from the earlier broadcast {WHO_LABEL[audience.who]}.</p>}
          </div>
          {["leads", "customers", "conversations"].includes(audience.source) && (
            <div><label className={label} htmlFor="bc-div">Division</label>
              <select id="bc-div" className={input} value={audience.division} onChange={(e) => setA("division", e.target.value)}>
                <option value="">All</option>
                {divisions.map((d) => <option key={d.id} value={d.slug}>{d.slug}</option>)}
              </select></div>
          )}
          {audience.source === "leads" && (
            <>
              <div><span className={label}>Stages (none ticked = all)</span>
                <div className="flex flex-wrap gap-1.5">
                  {stages.map((s) => {
                    const on = audience.stages.includes(s.label);
                    return <button key={s.key} type="button" onClick={() => setA("stages", on ? audience.stages.filter((x) => x !== s.label) : [...audience.stages, s.label])}
                                   className={`text-xs px-2 py-1 rounded-full border ${on ? "bg-[var(--color-primary)] text-white border-transparent" : "border-[var(--color-border)]"}`}>{s.label}</button>;
                  })}
                </div></div>
              <div><label className={label} htmlFor="bc-ls">Lead source</label>
                <select id="bc-ls" className={input} value={audience.lead_source} onChange={(e) => setA("lead_source", e.target.value)}>
                  <option value="">Any</option>
                  {values("lead_sources").map((v) => <option key={v} value={v}>{v}</option>)}
                </select></div>
              <div className="grid grid-cols-2 gap-2">
                <div><label className={label} htmlFor="bc-from">Lead date from</label><input id="bc-from" type="date" className={input} value={audience.date_from} onChange={(e) => setA("date_from", e.target.value)} /></div>
                <div><label className={label} htmlFor="bc-to">to</label><input id="bc-to" type="date" className={input} value={audience.date_to} onChange={(e) => setA("date_to", e.target.value)} /></div>
              </div>
            </>
          )}
          {["leads", "conversations"].includes(audience.source) && (
            <div><span className={label}>Handled by</span><StaffPicker value={audience.assigned_to} onChange={(v) => setA("assigned_to", v)} placeholder="Anyone" /></div>
          )}
          {audience.source === "conversations" && (
            <div className="grid grid-cols-2 gap-2">
              <div><label className={label} htmlFor="bc-tag">Tag</label><input id="bc-tag" className={input} value={audience.tag} onChange={(e) => setA("tag", e.target.value)} placeholder="e.g. sofa" /></div>
              <div><label className={label} htmlFor="bc-st">Chat status</label>
                <select id="bc-st" className={input} value={audience.status} onChange={(e) => setA("status", e.target.value)}>
                  <option value="">Any</option><option value="open">Open</option><option value="pending">Pending</option><option value="resolved">Resolved</option>
                </select></div>
            </div>
          )}
          {audience.source === "numbers" && (
            <div><label className={label} htmlFor="bc-nums">Numbers (one per line; "Name, number" also works)</label>
              <textarea id="bc-nums" rows={6} className={`${input} py-2`} value={audience.numbers} onChange={(e) => setA("numbers", e.target.value)} placeholder={"Asha, 98480 12345\n+971 50 123 4567"} /></div>
          )}
          <div className="rounded border border-[var(--color-border)] p-3 text-sm" data-testid="wa-audience-preview">
            {!preview ? "Counting…" : (
              <>
                <div className="font-semibold">{preview.count} {preview.count === 1 ? "person" : "people"} will get it</div>
                <div className="text-xs text-[var(--color-text-muted)]">
                  Left out: {preview.skipped?.opted_out || 0} opted out · {preview.skipped?.invalid || 0} without a usable number · {preview.skipped?.repeated || 0} repeated
                </div>
                {preview.too_many && <div className="text-xs text-[var(--color-danger)] mt-1">That's over {preview.max}: narrow the list.</div>}
                {preview.sample?.length > 0 && (
                  <ul className="mt-2 text-xs space-y-0.5">{preview.sample.map((p, i) => <li key={i}>{p.name || "—"} · {p.phone}</li>)}</ul>
                )}
              </>
            )}
          </div>
          {tpl?.category === "MARKETING" && <p className="text-xs text-[var(--color-text-muted)]">Marketing messages carry Meta's per-message charge and need the person to have agreed to hear from you.</p>}
        </div>
      </div>
    </Dialog>
  );
}

const RECIPIENT_WORD = { queued: "Waiting", sent: "Sent", delivered: "Delivered", read: "Read", replied: "Replied", failed: "Failed", skipped: "Left out" };

function BroadcastDetail({ id, canEdit, onClose, onChanged, onRetarget }) {
  const [b, setB] = useState(null);
  const [filter, setFilter] = useState("");
  const load = useCallback(async () => {
    try { const { data } = await api.get(`/whatsapp/broadcasts/${id}`, { skipCache: true }); setB(data); }
    catch (e) { toast.error(err(e, "Could not open the broadcast")); onClose(); }
  }, [id, onClose]);
  useEffect(() => { load(); }, [load]);
  const cancel = async () => {
    try { const { data } = await api.post(`/whatsapp/broadcasts/${id}/cancel`); setB(data); onChanged(); toast.success("Stopped"); }
    catch (e) { toast.error(err(e, "Could not stop it")); }
  };
  const shown = useMemo(() => (b?.recipients || []).filter((r) => !filter || r.status === filter), [b, filter]);
  return (
    <Dialog title={b?.name || "Broadcast"} size="xl" drawer onClose={onClose}
            footer={b && <>
              {canEdit && ["scheduled", "sending"].includes(b.status) && <Button variant="danger-outline" icon={Ban} onClick={cancel}>Stop</Button>}
              {canEdit && b.status === "sent" && Object.keys(WHO_LABEL).map((who) => (
                <Button key={who} variant="secondary" icon={Repeat} onClick={() => onRetarget(b, who)}>Send again to those {WHO_LABEL[who]}</Button>
              ))}
            </>}>
      {!b ? "Loading…" : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Pill status={b.status} /> <span>Template <b>{b.template_name}</b></span>
            <span className="text-[var(--color-text-muted)]">by {b.created_by} · {fmtRelativeDateTime(b.created_at)}</span>
          </div>
          {b.error && <p className="text-sm text-[var(--color-danger)]">{b.error}</p>}
          <Funnel stats={b.stats} />
          <div className="flex items-center gap-2">
            <label className={label} htmlFor="bc-filter">Show</label>
            <select id="bc-filter" className={`${input} w-auto`} value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option value="">Everyone</option>
              {Object.entries(RECIPIENT_WORD).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </div>
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-[var(--color-text-muted)]"><tr><th className="py-1">Name</th><th>Number</th><th>Status</th><th>Note</th></tr></thead>
            <tbody>
              {shown.slice(0, 500).map((r) => (
                <tr key={r.id} className="border-t border-[var(--color-border)]">
                  <td className="py-1.5">{r.ref_type === "lead" && r.ref_id ? <Link className="text-[var(--color-primary)]" to={`/leads/${r.ref_id}`}>{r.name || "Lead"}</Link> : (r.name || "—")}</td>
                  <td className="tabular-nums">+{r.wa}</td>
                  <td>{RECIPIENT_WORD[r.status] || r.status}</td>
                  <td className="text-xs text-[var(--color-text-muted)]">{r.error || ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {shown.length > 500 && <p className="text-xs text-[var(--color-text-muted)]">Showing the first 500 of {shown.length}.</p>}
        </div>
      )}
    </Dialog>
  );
}

// ───────────────────────────── Templates ─────────────────────────────

function Templates({ data, reload, setData, isAdmin }) {
  const [syncing, setSyncing] = useState(false);
  const [making, setMaking] = useState(false);
  const sync = async () => {
    setSyncing(true);
    try {
      const { data: d } = await api.post("/whatsapp/wa-templates/sync");
      setData(d);
      toast.success(`${d.read} templates read from Meta`);
      if (d.warning) toast.warning(d.warning);
    } catch (e) { toast.error(err(e, "Could not read the templates from Meta")); }
    finally { setSyncing(false); }
  };
  const rows = data?.templates || [];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-[var(--color-text-muted)] max-w-2xl">
          Meta only lets a business write first (or after 24 hours of silence) with a template it has approved. Approved
          templates are used for broadcasts and from the Inbox's Template button.
        </p>
        {isAdmin && (
          <div className="flex gap-2">
            <Button variant="secondary" icon={RefreshCw} loading={syncing} disabled={!data?.can_manage} onClick={sync}>Read from Meta</Button>
            <Button icon={Plus} disabled={!data?.can_manage} onClick={() => setMaking(true)} data-testid="wa-new-template">New template</Button>
          </div>
        )}
      </div>
      {isAdmin && data && !data.can_manage && (
        <p className="text-xs text-[var(--color-text-muted)]">To read or add templates here, the owner adds the WhatsApp Business Account ID (WHATSAPP_WABA_ID) on the server.</p>
      )}
      {!data ? "Loading…" : rows.length === 0 ? (
        <div className="rounded border border-dashed border-[var(--color-border)] p-6 text-center text-sm text-[var(--color-text-muted)]">No templates yet.</div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {rows.map((t) => (
            <div key={t.id} className="rounded border border-[var(--color-border)] p-3 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-sm font-semibold break-all">{t.name}</span><Pill status={t.status} />
              </div>
              <div className="text-xs text-[var(--color-text-muted)]">{data.languages?.[t.language] || t.language} · {String(t.category || "").toLowerCase()}{t.params ? ` · ${t.params} field${t.params > 1 ? "s" : ""}` : ""}</div>
              <div className="rounded bg-[#e7fbe6] p-2 text-sm whitespace-pre-wrap">
                {t.header_text && <div className="font-semibold">{t.header_text}</div>}
                {t.body}
                {t.footer && <div className="text-xs text-[var(--color-text-muted)] mt-1">{t.footer}</div>}
              </div>
              {t.rejected_reason && <p className="text-xs text-[var(--color-danger)]">Meta: {t.rejected_reason}</p>}
              {t.status === "APPROVED" && t.unsupported && <p className="text-xs text-[var(--color-text-muted)]">Not offered for sending: {t.unsupported}</p>}
            </div>
          ))}
        </div>
      )}
      {making && <NewTemplate data={data} onClose={() => setMaking(false)} onDone={() => { setMaking(false); reload(); }} />}
    </div>
  );
}

function NewTemplate({ data, onClose, onDone }) {
  const [t, setT] = useState({ name: "", category: "MARKETING", language: "en", header_text: "", body: "", footer: "Reply STOP to stop offers", examples: [], quick_replies: ["", "", ""], url_text: "", url: "" });
  const [busy, setBusy] = useState(false);
  const n = useMemo(() => {
    const nums = [...String(t.body).matchAll(/\{\{\s*(\d+)\s*\}\}/g)].map((m) => Number(m[1]));
    return nums.length ? Math.max(...nums) : 0;
  }, [t.body]);
  const set = (k, v) => setT((x) => ({ ...x, [k]: v }));
  const addField = () => set("body", `${t.body}{{${n + 1}}}`);
  const submit = async () => {
    setBusy(true);
    try {
      await api.post("/whatsapp/wa-templates", { ...t, examples: Array.from({ length: n }, (_, i) => t.examples[i] || ""), quick_replies: t.quick_replies.filter(Boolean) });
      toast.success("Sent to Meta for approval");
      onDone();
    } catch (e) { toast.error(err(e, "Could not submit the template")); }
    finally { setBusy(false); }
  };
  return (
    <Dialog title="New template" size="lg" onClose={onClose}
            footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={submit}>Send to Meta for approval</Button></>}>
      <div className="space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <div className="sm:col-span-3"><label className={label} htmlFor="tp-name">Name (small letters, numbers and _)</label>
            <input id="tp-name" className={input} value={t.name} onChange={(e) => set("name", e.target.value)} placeholder="diwali_offer_2026" /></div>
          <div><label className={label} htmlFor="tp-cat">Kind</label>
            <select id="tp-cat" className={input} value={t.category} onChange={(e) => set("category", e.target.value)}>
              <option value="MARKETING">Marketing (offers, invitations)</option><option value="UTILITY">Utility (order / delivery / payment updates)</option>
            </select></div>
          <div><label className={label} htmlFor="tp-lang">Language</label>
            <select id="tp-lang" className={input} value={t.language} onChange={(e) => set("language", e.target.value)}>
              {Object.entries(data?.languages || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select></div>
          <div><label className={label} htmlFor="tp-head">Heading (optional)</label>
            <input id="tp-head" className={input} maxLength={60} value={t.header_text} onChange={(e) => set("header_text", e.target.value)} /></div>
        </div>
        <div>
          <div className="flex items-center justify-between"><label className={label} htmlFor="tp-body">Message</label>
            <button type="button" className="text-xs text-[var(--color-primary)]" onClick={addField}>+ Add a field {`{{${n + 1}}}`}</button></div>
          <textarea id="tp-body" rows={6} maxLength={1024} className={`${input} py-2`} value={t.body} onChange={(e) => set("body", e.target.value)}
                    placeholder={"Hi {{1}}, our Diwali offer at {{2}} is on: up to 30% off sofas till 15 Nov. Visit us in Kondapur."} />
          <p className="text-[11px] text-[var(--color-text-muted)]">Put words before the first field and after the last one; Meta refuses a message that starts or ends with a field.</p>
        </div>
        {Array.from({ length: n }, (_, i) => (
          <div key={i}><label className={label} htmlFor={`tp-ex-${i}`}>Example for {`{{${i + 1}}}`}</label>
            <input id={`tp-ex-${i}`} className={input} value={t.examples[i] || ""} onChange={(e) => { const ex = [...t.examples]; ex[i] = e.target.value; set("examples", ex); }} placeholder={i === 0 ? "Asha" : "Madio Furniture"} /></div>
        ))}
        <div><label className={label} htmlFor="tp-foot">Footer (optional)</label>
          <input id="tp-foot" className={input} maxLength={60} value={t.footer} onChange={(e) => set("footer", e.target.value)} /></div>
        <div><span className={label}>Quick-reply buttons (optional)</span>
          <div className="grid grid-cols-3 gap-2">{t.quick_replies.map((q, i) => (
            <input key={i} className={input} maxLength={25} aria-label={`Quick reply ${i + 1}`} value={q} placeholder={["Interested", "Call me", "Not now"][i]}
                   onChange={(e) => set("quick_replies", t.quick_replies.map((x, j) => (j === i ? e.target.value : x)))} />))}</div></div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <div><label className={label} htmlFor="tp-ut">Link button words (optional)</label><input id="tp-ut" className={input} maxLength={25} value={t.url_text} onChange={(e) => set("url_text", e.target.value)} placeholder="See the catalogue" /></div>
          <div><label className={label} htmlFor="tp-url">Link</label><input id="tp-url" className={input} value={t.url} onChange={(e) => set("url", e.target.value)} placeholder="https://" /></div>
        </div>
      </div>
    </Dialog>
  );
}

// ───────────────────────────── Auto-replies ─────────────────────────────

const DAY = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const KIND_HELP = {
  welcome: "The first time someone writes",
  keyword: "When the message has one of these words",
  away: "Outside business hours",
};
let ruleSeq = 0;

function AutoReplies({ isAdmin }) {
  const [s, setS] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.get("/whatsapp/auto-replies", { skipCache: true }).then(({ data }) => setS(data)).catch((e) => toast.error(err(e, "Could not load auto-replies")));
  }, []);
  if (!s) return <p className="text-sm">Loading…</p>;
  const set = (k, v) => setS((x) => ({ ...x, [k]: v }));
  const setRule = (i, patch) => set("rules", s.rules.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const addRule = (kind) => set("rules", [...s.rules, {
    id: `new${Date.now()}${ruleSeq++}`, kind, name: "", keywords: [], match: "contains", active: true, cooldown_hours: 12, assign_to: "", tag: "",
    reply: kind === "welcome" ? "Hi {first_name}, thanks for writing to {company}. Someone from our team will reply shortly."
      : kind === "away" ? "Thanks for your message. We're closed right now and will reply when we open." : "",
  }]);
  const save = async () => {
    setBusy(true);
    try { const { data } = await api.put("/whatsapp/auto-replies", s); setS(data); toast.success("Auto-replies saved"); }
    catch (e) { toast.error(err(e, "Could not save")); }
    finally { setBusy(false); }
  };
  const ro = !isAdmin;
  return (
    <div className="space-y-4 max-w-3xl">
      <label className="flex items-center gap-2 text-sm font-semibold">
        <input type="checkbox" disabled={ro} checked={s.enabled} onChange={(e) => set("enabled", e.target.checked)} data-testid="wa-auto-enabled" />
        Send auto-replies
      </label>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" disabled={ro} checked={s.optout_reply} onChange={(e) => set("optout_reply", e.target.checked)} />
        Confirm when someone replies STOP or START (they are always taken off or put back on the list)
      </label>
      <div className="rounded border border-[var(--color-border)] p-3 space-y-2">
        <div className="text-sm font-semibold">Business hours (India time)</div>
        <div className="flex flex-wrap gap-1.5">
          {DAY.map((d, i) => {
            const on = s.hours.days.includes(i);
            return <button key={d} type="button" disabled={ro} onClick={() => set("hours", { ...s.hours, days: on ? s.hours.days.filter((x) => x !== i) : [...s.hours.days, i].sort() })}
                           className={`text-xs px-2 py-1 rounded-full border ${on ? "bg-[var(--color-primary)] text-white border-transparent" : "border-[var(--color-border)]"}`}>{d}</button>;
          })}
        </div>
        <div className="flex items-center gap-2 text-sm">
          <input type="time" disabled={ro} className={`${input} w-auto`} aria-label="Opens at" value={s.hours.start} onChange={(e) => set("hours", { ...s.hours, start: e.target.value })} /> to
          <input type="time" disabled={ro} className={`${input} w-auto`} aria-label="Closes at" value={s.hours.end} onChange={(e) => set("hours", { ...s.hours, end: e.target.value })} />
        </div>
      </div>
      <p className="text-xs text-[var(--color-text-muted)]">Replies can use {"{first_name}"} and {"{company}"} (the division's name). Each reply is sent to a person at most once in its wait time.</p>
      {s.rules.map((r, i) => (
        <div key={r.id} className="rounded border border-[var(--color-border)] p-3 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide">{r.kind}</span>
            <span className="text-xs text-[var(--color-text-muted)]">{KIND_HELP[r.kind]}</span>
            <label className="ml-auto flex items-center gap-1 text-xs"><input type="checkbox" disabled={ro} checked={r.active !== false} onChange={(e) => setRule(i, { active: e.target.checked })} /> On</label>
            {!ro && <button type="button" aria-label="Remove auto-reply" onClick={() => set("rules", s.rules.filter((_, j) => j !== i))} className="p-1 text-[var(--color-danger)]"><Trash2 size={15} /></button>}
          </div>
          {r.kind === "keyword" && (
            <div className="grid grid-cols-1 sm:grid-cols-[1fr_10rem] gap-2">
              <input className={input} disabled={ro} aria-label="Words" placeholder="price, rate, cost" value={(r.keywords || []).join(", ")}
                     onChange={(e) => setRule(i, { keywords: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} />
              <select className={input} disabled={ro} aria-label="How the words match" value={r.match} onChange={(e) => setRule(i, { match: e.target.value })}>
                <option value="contains">Has the word</option><option value="exact">Is exactly</option><option value="starts">Starts with</option>
              </select>
            </div>
          )}
          <textarea rows={3} disabled={ro} className={`${input} py-2`} aria-label="Reply" value={r.reply} onChange={(e) => setRule(i, { reply: e.target.value })} />
          <WhatsAppMenuEditor value={r.menu} disabled={ro} onChange={(m) => setRule(i, { menu: m })} />
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 items-end">
            <div><span className={label}>Give the chat to</span>{ro ? <div className="text-sm">{r.assign_to || "—"}</div> : <StaffPicker value={r.assign_to} onChange={(v) => setRule(i, { assign_to: v })} placeholder="Nobody" />}</div>
            <div><label className={label} htmlFor={`ar-tag-${i}`}>Tag the chat</label><input id={`ar-tag-${i}`} disabled={ro} className={input} value={r.tag || ""} onChange={(e) => setRule(i, { tag: e.target.value })} /></div>
            <div><label className={label} htmlFor={`ar-cd-${i}`}>Wait before repeating (hours)</label><input id={`ar-cd-${i}`} type="number" min={0} disabled={ro} className={input} value={r.cooldown_hours} onChange={(e) => setRule(i, { cooldown_hours: Number(e.target.value) })} /></div>
          </div>
        </div>
      ))}
      {!ro && (
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" icon={Plus} onClick={() => addRule("welcome")}>Welcome</Button>
          <Button variant="secondary" icon={Plus} onClick={() => addRule("keyword")}>Keyword reply</Button>
          <Button variant="secondary" icon={Plus} onClick={() => addRule("away")}>Away message</Button>
          <Button className="ml-auto" loading={busy} onClick={save} data-testid="wa-auto-save">Save</Button>
        </div>
      )}
      {ro && <p className="text-xs text-[var(--color-text-muted)]">Only an administrator can change auto-replies.</p>}
    </div>
  );
}

// ───────────────────────────── Opt-outs ─────────────────────────────

// ───────────────────────────── Team inbox ─────────────────────────────

/** Names picked one at a time with the staff picker, shown as chips. */
function NamesPicker({ names, onChange, ro }) {
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-1.5">
        {names.length === 0 && <span className="text-xs text-[var(--color-text-muted)]">Nobody yet</span>}
        {names.map((n) => (
          <span key={n} className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded-full bg-[var(--color-surface-2,#f3f4f6)]">
            {n}
            {!ro && <button type="button" aria-label={`Remove ${n}`} onClick={() => onChange(names.filter((x) => x !== n))}>×</button>}
          </span>
        ))}
      </div>
      {!ro && <StaffPicker value="" onChange={(v) => v && !names.includes(v) && onChange([...names, v])} placeholder="Add a person…" />}
    </div>
  );
}

/** Who gets a new chat (lead owner first, then in turn by division), the reply target, and saved replies.
 * Settings keys whatsapp_routing and whatsapp_quick_replies; admin only. docs/WHATSAPP.md "Team inbox". */
function TeamInbox({ isAdmin }) {
  const { divisions } = useTenantConfig();
  const [r, setR] = useState(null);
  const [quick, setQuick] = useState(null);
  const [busy, setBusy] = useState("");
  useEffect(() => {
    api.get("/whatsapp/routing", { skipCache: true }).then(({ data }) => setR(data)).catch((e) => toast.error(err(e, "Could not load the settings")));
    api.get("/whatsapp/quick-replies", { skipCache: true }).then(({ data }) => setQuick(data.rows || [])).catch(() => setQuick([]));
  }, []);
  if (!r || !quick) return <p className="text-sm">Loading…</p>;
  const ro = !isAdmin;
  const set = (k, v) => setR((x) => ({ ...x, [k]: v }));
  const setPool = (div, names) => set("pools", { ...r.pools, [div]: names });
  const setQ = (i, patch) => setQuick((q) => q.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const saveRouting = async () => {
    setBusy("routing");
    try { const { data } = await api.put("/whatsapp/routing", r); setR(data); toast.success("Saved"); }
    catch (e) { toast.error(err(e, "Could not save")); }
    finally { setBusy(""); }
  };
  const saveQuick = async () => {
    setBusy("quick");
    try { const { data } = await api.put("/whatsapp/quick-replies", { rows: quick }); setQuick(data.rows || []); toast.success("Saved replies saved"); }
    catch (e) { toast.error(err(e, "Could not save")); }
    finally { setBusy(""); }
  };
  return (
    <div className="space-y-4 max-w-3xl" data-testid="wa-team-inbox">
      <p className="text-sm text-[var(--color-text-muted)]">
        Each person sees the chats given to them. Whether a Role sees only its own chats, its team's or all of them is set
        in Role Manager under <b>WhatsApp Inbox</b>. Administrators always see every chat.
      </p>
      <div className="rounded border border-[var(--color-border)] p-3 space-y-3">
        <label className="flex items-center gap-2 text-sm font-semibold">
          <input type="checkbox" disabled={ro} checked={r.enabled} onChange={(e) => set("enabled", e.target.checked)} data-testid="wa-routing-enabled" />
          Hand out new chats on their own
        </label>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" disabled={ro} checked={r.by_owner} onChange={(e) => set("by_owner", e.target.checked)} />
          <span>Give a chat to whoever handles the customer's lead first</span>
        </label>
        <p className="text-xs text-[var(--color-text-muted)]">
          Otherwise it goes to the next person in turn for its division. When the division isn't known (a new number),
          it goes to the next person in the general list. Deactivated staff are skipped. An auto-reply that gives the chat
          to someone comes first.
        </p>
        {divisions.map((d) => (
          <div key={d.id}><span className={label}>{d.slug}</span>
            <NamesPicker ro={ro} names={r.pools[d.slug] || []} onChange={(n) => setPool(d.slug, n)} /></div>
        ))}
        <div><span className={label}>General list (division not known)</span>
          <NamesPicker ro={ro} names={r.general || []} onChange={(n) => set("general", n)} /></div>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <label htmlFor="wa-reply-within">Reply target: within</label>
          <input id="wa-reply-within" type="number" min={5} max={1440} disabled={ro} className={`${input} w-24`}
                 value={r.reply_within_minutes} onChange={(e) => set("reply_within_minutes", Number(e.target.value))} />
          <span>minutes. A chat waiting longer shows in red in the Inbox.</span>
        </div>
        {!ro && <Button loading={busy === "routing"} onClick={saveRouting} data-testid="wa-routing-save">Save</Button>}
      </div>

      <div className="rounded border border-[var(--color-border)] p-3 space-y-2">
        <div className="text-sm font-semibold">Saved replies</div>
        <p className="text-xs text-[var(--color-text-muted)]">
          Staff pick these from the ⚡ button in the Inbox. They can use {"{first_name}"}, {"{company}"} (the division's
          name) and {"{staff}"} (the person replying). A reply kept for one division is only offered on its chats.
        </p>
        {quick.map((q, i) => (
          <div key={q.id} className="rounded border border-[var(--color-border)] p-2 space-y-1.5">
            <div className="grid grid-cols-[1fr_10rem_auto] gap-2 items-center">
              <input className={input} disabled={ro} aria-label="Name" placeholder="Showroom address" value={q.title} onChange={(e) => setQ(i, { title: e.target.value })} />
              <select className={input} disabled={ro} aria-label="Division" value={q.division || ""} onChange={(e) => setQ(i, { division: e.target.value })}>
                <option value="">Every division</option>
                {divisions.map((d) => <option key={d.id} value={d.slug}>{d.slug}</option>)}
              </select>
              {!ro && <button type="button" aria-label="Remove saved reply" className="p-1 text-[var(--color-danger)]" onClick={() => setQuick(quick.filter((_, j) => j !== i))}><Trash2 size={15} /></button>}
            </div>
            <textarea rows={2} disabled={ro} className={`${input} py-2`} aria-label="Reply" value={q.text} onChange={(e) => setQ(i, { text: e.target.value })} />
          </div>
        ))}
        {!ro && (
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" icon={Plus} onClick={() => setQuick([...quick, { id: `new${Date.now()}`, title: "", text: "", division: "" }])}>Add a saved reply</Button>
            <Button className="ml-auto" loading={busy === "quick"} onClick={saveQuick} data-testid="wa-quick-save">Save</Button>
          </div>
        )}
      </div>
      {ro && <p className="text-xs text-[var(--color-text-muted)]">Only an administrator can change these.</p>}
    </div>
  );
}

// ───────────────────────────── Leads from WhatsApp ─────────────────────────────

/** Salesforce web-to-lead for WhatsApp: every new chat, the lead tag, or a contact card a staff member shares with the
 * business number becomes a lead (source WhatsApp). Settings key whatsapp_lead_capture; admin only. */
function LeadCapture({ isAdmin }) {
  const { divisions } = useTenantConfig();
  const [s, setS] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.get("/whatsapp/lead-capture", { skipCache: true }).then(({ data }) => setS(data)).catch((e) => toast.error(err(e, "Could not load the settings")));
  }, []);
  if (!s) return <p className="text-sm">Loading…</p>;
  const ro = !isAdmin;
  const set = (k, v) => setS((x) => ({ ...x, [k]: v }));
  const setRow = (i, patch) => set("forwarders", s.forwarders.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const save = async () => {
    setBusy(true);
    try { const { data } = await api.put("/whatsapp/lead-capture", s); setS(data); toast.success("Saved"); }
    catch (e) { toast.error(err(e, "Could not save")); }
    finally { setBusy(false); }
  };
  return (
    <div className="space-y-4 max-w-3xl" data-testid="wa-lead-capture">
      <p className="text-sm text-[var(--color-text-muted)]">
        People who message the business number can become leads on their own (source <b>WhatsApp</b>). A number that is
        already a customer or has an open lead is never made twice: the chat joins what is there.
      </p>
      <div className="rounded border border-[var(--color-border)] p-3 space-y-2">
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" disabled={ro} checked={s.new_chats} onChange={(e) => set("new_chats", e.target.checked)} data-testid="wa-lead-new-chats" />
          <span><b>Every new chat becomes a lead.</b> The first message from a number the CRM doesn't know makes a lead.</span>
        </label>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span><b>Tag that makes a lead:</b> #</span>
          <input className={`${input} w-32`} disabled={ro} aria-label="Lead tag" value={s.tag} onChange={(e) => set("tag", e.target.value)} placeholder="lead" />
          <span className="text-xs text-[var(--color-text-muted)]">Put it on a chat in the Inbox, or let an auto-reply add it (e.g. when someone asks "price"). Empty = off.</span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <div><label className={label} htmlFor="lc-div">Division for these leads</label>
            <select id="lc-div" className={input} disabled={ro} value={s.division} onChange={(e) => set("division", e.target.value)}>
              <option value="">Leave blank</option>
              {divisions.map((d) => <option key={d.id} value={d.slug}>{d.slug}</option>)}
            </select></div>
          <div><span className={label}>Hand them to</span>
            {ro ? <div className="text-sm">{s.assign_to || "—"}</div> : <StaffPicker value={s.assign_to} onChange={(v) => set("assign_to", v)} placeholder="Whoever the chat is with" />}</div>
        </div>
      </div>

      <div className="rounded border border-[var(--color-border)] p-3 space-y-2">
        <div className="text-sm font-semibold">Staff who share contacts</div>
        <p className="text-xs text-[var(--color-text-muted)]">
          For people who wrote to a staff member's own WhatsApp: open the chat, tap their name → <b>Share contact</b>, and
          send it to the business number. Each number on the card becomes a lead handled by that staff member, and the CRM
          replies with what it did. (Forwarding a message doesn't work: WhatsApp doesn't say who first wrote it.)
        </p>
        {s.forwarders.map((r, i) => (
          <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-2 items-center">
            {ro ? <div className="text-sm">{r.name}</div> : <StaffPicker value={r.name} onChange={(v) => setRow(i, { name: v })} placeholder="Staff member" />}
            <input className={input} disabled={ro} aria-label="Their WhatsApp number" value={r.phone} onChange={(e) => setRow(i, { phone: e.target.value })} placeholder="98480 12345" />
            {!ro && <button type="button" aria-label="Remove" className="p-1 text-[var(--color-danger)]" onClick={() => set("forwarders", s.forwarders.filter((_, j) => j !== i))}><Trash2 size={15} /></button>}
          </div>
        ))}
        {!ro && <Button variant="secondary" size="sm" icon={Plus} onClick={() => set("forwarders", [...s.forwarders, { name: "", phone: "" }])}>Add a staff number</Button>}
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" disabled={ro} checked={s.confirm_to_staff} onChange={(e) => set("confirm_to_staff", e.target.checked)} />
          Reply to the staff member with what was added
        </label>
      </div>
      {!ro ? <Button loading={busy} onClick={save} data-testid="wa-lead-save">Save</Button>
        : <p className="text-xs text-[var(--color-text-muted)]">Only an administrator can change these.</p>}
    </div>
  );
}

// ───────────────────────────── Follow-ups (flows with a WhatsApp template step) ─────────────────────────────
// Salesforce Journey Builder / Dynamics journeys: built in Flows, which already has triggers, waits and if / else.

function Journeys({ isAdmin }) {
  const [flows, setFlows] = useState(null);
  useEffect(() => {
    if (!isAdmin) { setFlows([]); return; }
    api.get("/flows", { skipCache: true })
      .then(({ data }) => setFlows((data || []).filter((f) => JSON.stringify(f.steps || []).includes('"whatsapp_template"'))))
      .catch(() => setFlows([]));
  }, [isAdmin]);
  return (
    <div className="space-y-3 max-w-3xl" data-testid="wa-journeys">
      <p className="text-sm text-[var(--color-text-muted)]">
        A follow-up sends WhatsApp templates on a schedule, for example a thank-you the day after a showroom visit, the catalogue
        three days later, and a reminder a week after a quotation. Build one in Flows: pick what starts it (a lead is made, a
        quotation is sent, a lead sits in a stage), add <b>Wait N days</b>, then <b>Send a WhatsApp template</b>. A template fills
        its fields from the record, such as {"{name}"}.
      </p>
      <p className="text-sm text-[var(--color-text-muted)]">
        A step skips anyone who replied STOP (Marketing templates), and by default anyone who wrote to you in the last 24 hours, so a
        person answers them instead.
      </p>
      {isAdmin ? (
        <>
          <Link to="/admin/flows" className="btn-primary inline-flex items-center gap-1.5 text-sm" data-testid="wa-journeys-open"><Plus size={14} /> Build a follow-up in Flows</Link>
          {flows === null ? "Loading…" : flows.length === 0 ? <p className="text-sm">No follow-up sends WhatsApp yet.</p> : (
            <ul className="text-sm divide-y divide-[var(--color-border)]">
              {flows.map((f) => (
                <li key={f.id} className="py-1.5 flex justify-between gap-2">
                  <span>{f.name} <span className="text-xs text-[var(--color-text-muted)]">{f.summary}</span></span>
                  <span className="text-xs">{f.active ? "On" : "Off"}</span>
                </li>))}
            </ul>
          )}
        </>
      ) : <p className="text-sm">An administrator builds follow-ups.</p>}
    </div>
  );
}

// ───────────────────────────── Consent ─────────────────────────────

function Consent({ canEdit, isAdmin }) {
  const [data, setData] = useState(null);
  const [phone, setPhone] = useState("");
  const [source, setSource] = useState("In showroom");
  const [note, setNote] = useState("");
  const load = useCallback(async () => {
    try { const { data: d } = await api.get("/whatsapp/consents", { skipCache: true }); setData(d); }
    catch (e) { toast.error(err(e, "Could not load the list")); setData({ rows: [], settings: {}, sources: [] }); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const add = async () => {
    try { await api.post("/whatsapp/consents", { phone, source, note }); setPhone(""); setNote(""); load(); toast.success("Agreement recorded"); }
    catch (e) { toast.error(err(e, "Could not record it")); }
  };
  const remove = async (p) => {
    try { await api.delete(`/whatsapp/consents/${encodeURIComponent(p)}`); load(); toast.success("Removed"); }
    catch (e) { toast.error(err(e, "Could not remove it")); }
  };
  const setNeeds = async (on) => {
    try { await api.put("/whatsapp/consent-settings", { marketing_needs_optin: on }); load(); toast.success("Saved"); }
    catch (e) { toast.error(err(e, "Could not save")); }
  };
  if (!data) return <p className="text-sm">Loading…</p>;
  return (
    <div className="space-y-3 max-w-3xl mb-8" data-testid="wa-consent">
      <h3 className="font-semibold text-sm">Agreed to offers</h3>
      <p className="text-sm text-[var(--color-text-muted)]">
        Meta asks that people agree before they get offers on WhatsApp. Keep a note of who agreed, how and when. Someone who replies START is added here by itself; someone who replies STOP is taken off.
      </p>
      <label className="text-sm flex items-center gap-2">
        <input type="checkbox" disabled={!isAdmin} checked={!!data.settings?.marketing_needs_optin} onChange={(e) => setNeeds(e.target.checked)} data-testid="wa-consent-needs" />
        Send Marketing templates only to people on this list (broadcasts, follow-ups and the Inbox)
      </label>
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          <input className={`${input} w-44`} aria-label="Number" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="98480 12345" />
          <select className={`${input} w-40`} aria-label="How they agreed" value={source} onChange={(e) => setSource(e.target.value)}>
            {(data.sources || []).map((x) => <option key={x}>{x}</option>)}
          </select>
          <input className={`${input} flex-1 min-w-[8rem]`} aria-label="Note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Signed the visit form" />
          <Button onClick={add} disabled={phone.replace(/\D/g, "").length < 6}>Record agreement</Button>
        </div>
      )}
      {data.rows.length === 0 ? <p className="text-sm">No agreements recorded yet.</p> : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-[var(--color-text-muted)]"><tr><th className="py-1">Number</th><th>How</th><th>When, by</th><th /></tr></thead>
          <tbody>{data.rows.map((r) => (
            <tr key={r.phone} className="border-t border-[var(--color-border)]">
              <td className="py-1.5 tabular-nums">+{r.phone}</td>
              <td className="text-xs">{r.source}{r.note ? `: ${r.note}` : ""}</td>
              <td className="text-xs">{fmtRelativeDateTime(r.at)}{r.by ? `, ${r.by}` : ""}</td>
              <td className="text-right">{canEdit && <Button size="sm" variant="ghost" onClick={() => remove(r.phone)}>Remove</Button>}</td>
            </tr>))}</tbody>
        </table>
      )}
      <h3 className="font-semibold text-sm pt-2">Opted out</h3>
    </div>
  );
}

function OptOuts({ canEdit }) {
  const [rows, setRows] = useState(null);
  const [phone, setPhone] = useState("");
  const [reason, setReason] = useState("");
  const load = useCallback(async () => {
    try { const { data } = await api.get("/whatsapp/optouts", { skipCache: true }); setRows(data); }
    catch (e) { toast.error(err(e, "Could not load the list")); setRows([]); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const add = async () => {
    try { await api.post("/whatsapp/optouts", { phone, reason }); setPhone(""); setReason(""); load(); toast.success("Taken off offers"); }
    catch (e) { toast.error(err(e, "Could not add the number")); }
  };
  const remove = async (p) => {
    try { await api.delete(`/whatsapp/optouts/${encodeURIComponent(p)}`); load(); toast.success("Back on offers"); }
    catch (e) { toast.error(err(e, "Could not remove the number")); }
  };
  return (
    <div className="space-y-3 max-w-3xl">
      <p className="text-sm text-[var(--color-text-muted)]">
        People who replied STOP, or whom staff took off. They get no broadcasts and no Marketing templates; replies to their own messages still go.
      </p>
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          <input className={`${input} w-48`} aria-label="Number" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="98480 12345" />
          <input className={`${input} flex-1 min-w-[10rem]`} aria-label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Asked on the phone" />
          <Button onClick={add} disabled={phone.replace(/\D/g, "").length < 6}>Take off offers</Button>
        </div>
      )}
      {rows === null ? "Loading…" : rows.length === 0 ? <p className="text-sm">Nobody has opted out.</p> : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-[var(--color-text-muted)]"><tr><th className="py-1">Number</th><th>How</th><th>When</th><th /></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.phone} className="border-t border-[var(--color-border)]">
              <td className="py-1.5 tabular-nums">+{r.phone}</td>
              <td className="text-xs">{r.source}{r.reason ? `: ${r.reason}` : ""}</td>
              <td className="text-xs">{fmtRelativeDateTime(r.created_at)}</td>
              <td className="text-right">{canEdit && <Button size="sm" variant="ghost" onClick={() => remove(r.phone)}>Opt back in</Button>}</td>
            </tr>))}</tbody>
        </table>
      )}
    </div>
  );
}
