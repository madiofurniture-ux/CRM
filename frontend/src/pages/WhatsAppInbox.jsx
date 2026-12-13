import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import StaffPicker from "@/components/StaffPicker";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import PdfPreviewModal from "@/components/PdfPreviewModal";
import api, { formatApiError } from "@/lib/api";
import { downloadFile } from "@/lib/pdf";
import { fmtDate, fmtRelativeDateTime, inrFull, todayIST } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { toast } from "sonner";
import { displayPhone, matchesSearch } from "@/lib/phone";
import {
  Send, Link2, Unlink, Search, X, ExternalLink, ChevronLeft, UserPlus, ListTodo, Paperclip, FileText, Mic, Download,
  MessageSquareText, Clock, BellOff, Bell, Tag, Megaphone, Zap, Hourglass, ListChecks,
} from "lucide-react";
import WhatsAppMenuEditor from "@/components/WhatsAppMenuEditor";

const POLL_MS = 15000;
// What the server accepts for a file sent from here (see WHATSAPP_SEND_TYPES in server.py).
const SEND_ACCEPT = ".pdf,.jpg,.jpeg,.png,.xlsx,.docx";
const MAX_SEND_BYTES = 20 * 1024 * 1024;
const mediaPath = (m) => `/whatsapp/messages/${m.id}/media`;
const baseType = (m) => String(m.media_mime_type || "").split(";")[0].trim().toLowerCase();

const STATUSES = ["open", "pending", "resolved"];
/** How long a customer has waited for our reply: 4m, 2h 10m, 3d. */
const waitLabel = (m) => (m < 60 ? `${m}m` : m < 1440 ? `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ""}` : `${Math.floor(m / 1440)}d`);
const STATUS_TONE = {
  open: "bg-[var(--brand-soft)] text-[var(--brand)]",
  pending: "bg-amber-50 text-amber-700",
  resolved: "bg-[var(--moss-soft,#eafaf1)] text-[var(--color-success,#0a8a4a)]",
};

function StatusPill({ status }) {
  return (
    <span className={`text-[10px] font-semibold uppercase tracking-wide px-1.5 py-0.5 rounded ${STATUS_TONE[status] || "bg-[var(--surface-2)] text-[var(--ink-2)]"}`}>
      {status || "open"}
    </span>
  );
}

/** A conversation's own `contact_name` already says who it's linked to (a
 * customer/lead's name, or a Visitor's "WhatsApp 1234", or the bare phone
 * number for nothing matched) — this just says WHAT kind of link, for the
 * small label next to it. */
function linkLabel(c) {
  if (c.customer_id) return "Customer";
  if (c.lead_id) return "Lead";
  if (c.visitor_id) return "Visitor";
  return "Unlinked";
}

export default function WhatsAppInbox() {
  const { canDo, user } = useAuth();
  const { divisions } = useTenantConfig();
  const canEdit = canDo("whatsapp", "edit");
  const canReply = canDo("whatsapp", "create");
  const canMakeLead = canEdit && canDo("leads", "create");
  const canMakeTask = canEdit && canDo("tasks", "create");
  const canSeeQuotes = canDo("quotes", "view");
  const canSendQuote = canReply && canSeeQuotes;

  const [rows, setRows] = useState([]);
  const [search, setSearch] = useState("");
  const [fStatus, setFStatus] = useState("");
  const [fDivision, setFDivision] = useState("");
  const [fAssignee, setFAssignee] = useState("");
  const [fTag, setFTag] = useState("");
  const [fWaiting, setFWaiting] = useState(false);
  const [quick, setQuick] = useState(null);   // null = closed; [] / rows = the saved replies for this chat
  const [activeId, setActiveId] = useState(null);
  const [detail, setDetail] = useState(null); // { conversation, messages }
  const [text, setText] = useState("");
  const [menu, setMenu] = useState(null);     // null = no menu; {} or a menu = the menu editor is open
  const [sending, setSending] = useState(false);
  const [panel, setPanel] = useState(null); // null | "link" | "lead" | "task" | "quote" | "template"
  const [attachment, setAttachment] = useState(null); // a File picked to send with the next reply
  const [pdfView, setPdfView] = useState(null); // a message whose PDF is open in the preview
  const bottomRef = useRef(null);
  const fileRef = useRef(null);

  const loadRows = async () => {
    const params = {};
    if (fStatus) params.status = fStatus;
    if (fDivision) params.division = fDivision;
    if (fAssignee) params.assigned_to = fAssignee;
    if (fTag) params.tag = fTag;
    if (fWaiting) params.waiting = "1";
    if (search) params.search = search;
    try {
      const { data } = await api.get("/whatsapp/conversations", { params, skipCache: true });
      setRows(data || []);
    } catch {
      setRows([]);
    }
  };

  const loadDetail = async (id) => {
    try {
      const { data } = await api.get(`/whatsapp/conversations/${id}`, { skipCache: true });
      setDetail(data);
      // The server just marked it read — reflect that locally without waiting
      // for the next poll, so the unread badge in the list clears right away.
      setRows((p) => p.map((r) => (r.id === id ? { ...r, unread_count: 0 } : r)));
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not open this conversation");
    }
  };

  useEffect(() => {
    loadRows();
    const t = setInterval(loadRows, POLL_MS);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fStatus, fDivision, fAssignee, fTag, fWaiting, search]);

  useEffect(() => {
    if (!activeId) { setDetail(null); return; }
    loadDetail(activeId);
    const t = setInterval(() => loadDetail(activeId), POLL_MS);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId]);

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [detail?.messages?.length]);

  const assignees = useMemo(() => [...new Set(rows.map((r) => r.assigned_to).filter(Boolean))].sort(), [rows]);
  const tagsSeen = useMemo(() => [...new Set([...rows.flatMap((r) => r.tags || []), fTag].filter(Boolean))].sort(), [rows, fTag]);

  const openConversation = (id) => { setActiveId(id); setPanel(null); setAttachment(null); setText(""); setQuick(null); setMenu(null); };
  const toggleQuick = async () => {
    if (quick) { setQuick(null); return; }
    try {
      const { data } = await api.get(`/whatsapp/conversations/${activeId}/quick-replies`, { skipCache: true });
      setQuick(data?.rows || []);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not load saved replies");
    }
  };
  const myName = user?.name || "";
  const togglePanel = (name) => setPanel((p) => (p === name ? null : name));
  const applyConversation = (updated) => {
    setDetail((d) => (d ? { ...d, conversation: updated } : d));
    setRows((p) => p.map((r) => (r.id === updated.id ? { ...r, ...updated } : r)));
  };

  const patchConversation = async (patch) => {
    if (!activeId) return;
    try {
      const { data } = await api.put(`/whatsapp/conversations/${activeId}`, patch);
      setDetail((d) => (d ? { ...d, conversation: { ...d.conversation, ...data } } : d));
      setRows((p) => p.map((r) => (r.id === activeId ? { ...r, ...data } : r)));
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not update the conversation");
    }
  };

  const addSent = (msg, summary) => {
    setDetail((d) => (d ? { ...d, messages: [...d.messages, msg] } : d));
    setRows((p) => p.map((r) => (r.id === msg.conversation_id ? { ...r, last_message_text: summary, last_message_at: msg.created_at } : r)));
  };

  const pickFile = (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";                 // picking the same file again still fires onChange
    if (!file) return;
    if (file.size > MAX_SEND_BYTES) { toast.error("That file is over 20 MB. Send a smaller one."); return; }
    setAttachment(file);
    setMenu(null);                       // a file goes without a menu; don't keep a hidden one for the next text
  };

  const send = async () => {
    const body = text.trim();
    if ((!body && !attachment) || !activeId || sending) return;
    setSending(true);
    try {
      if (attachment) {
        const form = new FormData();
        form.append("file", attachment);
        form.append("caption", body);
        const { data: msg } = await api.post(`/whatsapp/conversations/${activeId}/media`, form);
        addSent(msg, `📎 ${msg.media_file_name}`);
        setAttachment(null);
        setMenu(null);
      } else {
        const withMenu = menu && menu.kind ? menu : null;
        const { data: msg } = await api.post(`/whatsapp/conversations/${activeId}/messages`, withMenu ? { text: body, menu: withMenu } : { text: body });
        addSent(msg, msg.text || body);
        setMenu(null);
      }
      setText("");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not send the message");
    } finally {
      setSending(false);
    }
  };

  const conv = detail?.conversation;

  // STOP list: offers (broadcasts, Marketing templates) never go to an opted-out number.
  const toggleOptOut = async () => {
    if (!conv) return;
    try {
      if (conv.opted_out) await api.delete(`/whatsapp/optouts/${encodeURIComponent(conv.phone)}`);
      else await api.post("/whatsapp/optouts", { phone: conv.phone, phone_country_code: "", reason: "From the Inbox" });
      setDetail((d) => (d ? { ...d, conversation: { ...d.conversation, opted_out: !conv.opted_out } } : d));
      toast.success(conv.opted_out ? "Back on offers" : "Taken off offers");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not change it");
    }
  };

  return (
    <div className="flex flex-col h-screen">
      <Topbar title="WhatsApp Inbox" subtitle={`${rows.length} conversation${rows.length === 1 ? "" : "s"}`} />
      <SectionTabs group="whatsapp" />

      <div className="flex flex-1 min-h-0">
        {/* Conversation list */}
        <div className={`${activeId ? "hidden sm:flex" : "flex"} w-full sm:w-72 border-r border-[var(--border)] bg-[var(--surface)] flex-col shrink-0`}>
          <div className="p-2.5 space-y-1.5 border-b border-[var(--border-light)]">
            <div className="relative">
              <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)]" />
              <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name or number…"
                className="w-full pl-7 pr-2 py-1.5 text-sm border border-[var(--border)] rounded-lg" data-testid="whatsapp-search" />
            </div>
            <div className="flex gap-1.5">
              <select value={fStatus} onChange={(e) => setFStatus(e.target.value)} aria-label="Filter by status"
                className="flex-1 px-1.5 py-1 text-xs border border-[var(--border)] rounded-md bg-white" data-testid="whatsapp-filter-status">
                <option value="">All status</option>
                {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
              <select value={fDivision} onChange={(e) => setFDivision(e.target.value)} aria-label="Filter by division"
                className="flex-1 px-1.5 py-1 text-xs border border-[var(--border)] rounded-md bg-white" data-testid="whatsapp-filter-division">
                <option value="">All divisions</option>
                {divisions.map((d) => <option key={d.id} value={d.slug}>{d.slug}</option>)}
              </select>
            </div>
            <div className="flex gap-1.5">
              <button type="button" onClick={() => setFAssignee(fAssignee === myName ? "" : myName)} aria-pressed={fAssignee === myName}
                className={`flex-1 px-1.5 py-1 text-xs rounded-md border ${fAssignee === myName ? "bg-[var(--brand)] text-white border-transparent" : "border-[var(--border)] bg-white"}`}
                data-testid="whatsapp-filter-mine">Mine</button>
              <button type="button" onClick={() => setFWaiting((v) => !v)} aria-pressed={fWaiting}
                title="Chats where the customer is waiting for a reply from us"
                className={`flex-1 px-1.5 py-1 text-xs rounded-md border ${fWaiting ? "bg-[var(--brand)] text-white border-transparent" : "border-[var(--border)] bg-white"}`}
                data-testid="whatsapp-filter-waiting">Waiting on us</button>
            </div>
            {assignees.length > 0 && (
              <select value={fAssignee} onChange={(e) => setFAssignee(e.target.value)} aria-label="Filter by assignee"
                className="w-full px-1.5 py-1 text-xs border border-[var(--border)] rounded-md bg-white" data-testid="whatsapp-filter-assignee">
                <option value="">Anyone assigned</option>
                {assignees.map((a) => <option key={a} value={a}>{a}</option>)}
              </select>
            )}
            {tagsSeen.length > 0 && (
              <select value={fTag} onChange={(e) => setFTag(e.target.value)} aria-label="Filter by tag"
                className="w-full px-1.5 py-1 text-xs border border-[var(--border)] rounded-md bg-white" data-testid="whatsapp-filter-tag">
                <option value="">Any tag</option>
                {tagsSeen.map((t) => <option key={t} value={t}>#{t}</option>)}
              </select>
            )}
          </div>

          <div className="flex-1 overflow-y-auto">
            {rows.length === 0 && (
              <div className="text-xs text-[var(--ink-3)] text-center py-8 px-3">No conversations yet.</div>
            )}
            {rows.map((r) => (
              <button key={r.id} onClick={() => openConversation(r.id)} data-testid={`whatsapp-row-${r.id}`}
                className={`w-full text-left px-3 py-2.5 border-b border-[var(--border-light)] flex items-start gap-2 ${
                  activeId === r.id ? "bg-[var(--brand-soft)]" : "hover:bg-[var(--surface-2)]"}`}>
                <div className="w-9 h-9 rounded-full bg-[var(--brand)] text-white flex items-center justify-center text-xs font-bold shrink-0">
                  {(r.contact_name || r.phone || "?").slice(0, 2).toUpperCase()}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-sm font-medium text-[var(--ink)] truncate">{r.contact_name || r.phone}</span>
                    {r.unread_count > 0 && (
                      <span className="shrink-0 min-w-[16px] h-4 px-1 rounded-full bg-[var(--brand)] text-white text-[10px] font-bold flex items-center justify-center">
                        {r.unread_count}
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-[var(--ink-3)] truncate">{r.last_message_text || "No messages yet"}</div>
                  <div className="flex items-center gap-1.5 mt-1">
                    <StatusPill status={r.status} />
                    {r.division && <span className="text-[10px] text-[var(--ink-3)]">{r.division}</span>}
                    {r.assigned_to && <span className="text-[10px] text-[var(--ink-3)] truncate">· {r.assigned_to}</span>}
                    {r.window_open && <span className="text-[10px] text-[var(--color-success,#0a8a4a)]" title="They wrote in the last 24 hours: a free reply can go">● live</span>}
                    {r.waiting_minutes != null && (
                      <span className={`ml-auto inline-flex items-center gap-0.5 text-[10px] font-medium ${r.overdue ? "text-[var(--color-danger,#c0262d)]" : "text-amber-700"}`}
                        title={r.overdue ? "Waiting for our reply longer than the reply target" : "Waiting for our reply"} data-testid={`whatsapp-waiting-${r.id}`}>
                        <Hourglass size={10} />{waitLabel(r.waiting_minutes)}
                      </span>
                    )}
                  </div>
                  {r.tags?.length > 0 && (
                    <div className="flex flex-wrap gap-1 mt-1">
                      {r.tags.slice(0, 3).map((t) => <span key={t} className="text-[10px] px-1 rounded bg-[var(--surface-2)] text-[var(--ink-2)]">#{t}</span>)}
                    </div>
                  )}
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* Thread panel */}
        <div className={`${activeId ? "flex" : "hidden sm:flex"} flex-1 flex-col min-w-0`}>
          {!conv ? (
            <div className="flex-1 flex items-center justify-center text-sm text-[var(--ink-3)]">
              Pick a conversation to open it.
            </div>
          ) : (
            <>
              <div className="px-4 py-2.5 border-b border-[var(--border)] flex flex-wrap items-center gap-2">
                <button onClick={() => setActiveId(null)} className="sm:hidden p-1 -ml-1 rounded-md hover:bg-[var(--surface-2)] shrink-0"
                  aria-label="Back to conversations" data-testid="whatsapp-back">
                  <ChevronLeft size={18} />
                </button>
                <div className="min-w-0">
                  <div className="font-semibold text-sm text-[var(--ink)] truncate">{conv.contact_name || conv.phone}</div>
                  <div className="text-xs text-[var(--ink-3)] flex items-center gap-1.5">
                    {displayPhone(`+${String(conv.phone || "").replace(/^\+/, "")}`)}
                    <span className="text-[var(--ink-3)]">·</span>
                    <span>{linkLabel(conv)}</span>
                    {(conv.customer_id || conv.lead_id || conv.project_id) && (
                      <Link to={conv.customer_id ? `/customers/${conv.customer_id}` : conv.project_id ? `/projects/${conv.project_id}` : "/leads"}
                        className="inline-flex items-center gap-0.5 text-[var(--brand)] hover:underline" data-testid="whatsapp-open-linked">
                        Open <ExternalLink size={10} />
                      </Link>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5 mt-1">
                    <WindowBadge conv={conv} />
                    {conv.opted_out && (
                      <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-red-50 text-red-700" data-testid="whatsapp-opted-out">
                        <BellOff size={10} /> No offers (STOP)
                      </span>
                    )}
                    {conv.ad_label && (
                      <span className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-[var(--brand-soft)] text-[var(--brand)]" title="They came from a click-to-WhatsApp ad">
                        <Megaphone size={10} /> {conv.ad_label}
                      </span>
                    )}
                    <TagEditor tags={conv.tags || []} disabled={!canEdit} onChange={(tags) => patchConversation({ tags })} />
                  </div>
                </div>
                <div className="ml-auto flex flex-wrap items-center gap-1.5">
                  <select value={conv.status || "open"} onChange={(e) => patchConversation({ status: e.target.value })}
                    disabled={!canEdit} aria-label="Status"
                    className="px-2 py-1 text-xs border border-[var(--border)] rounded-md bg-white disabled:opacity-60" data-testid="whatsapp-status-select">
                    {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
                  </select>
                  <div className="w-36">
                    <StaffPicker value={conv.assigned_to || ""} onChange={(name) => patchConversation({ assigned_to: name })}
                      placeholder="Assign to…" testId="whatsapp-assign" />
                  </div>
                  {canEdit && (
                    <button onClick={() => togglePanel("link")}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-md border border-[var(--border)] hover:bg-[var(--surface-2)]"
                      data-testid="whatsapp-link-toggle">
                      <Link2 size={12} /> Link
                    </button>
                  )}
                  {canMakeLead && !conv.lead_id && (
                    <button onClick={() => togglePanel("lead")}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-md border border-[var(--border)] hover:bg-[var(--surface-2)]"
                      data-testid="whatsapp-lead-toggle">
                      <UserPlus size={12} /> Make lead
                    </button>
                  )}
                  {canReply && (
                    <button onClick={() => togglePanel("template")}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-md border border-[var(--border)] hover:bg-[var(--surface-2)]"
                      data-testid="whatsapp-template-toggle">
                      <MessageSquareText size={12} /> Template
                    </button>
                  )}
                  {canEdit && (
                    <button onClick={toggleOptOut} title={conv.opted_out ? "Send them offers again" : "Stop offers to this number"}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-md border border-[var(--border)] hover:bg-[var(--surface-2)]"
                      data-testid="whatsapp-optout-toggle">
                      {conv.opted_out ? <><Bell size={12} /> Offers on</> : <><BellOff size={12} /> No offers</>}
                    </button>
                  )}
                  {canSendQuote && (
                    <button onClick={() => togglePanel("quote")}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-md border border-[var(--border)] hover:bg-[var(--surface-2)]"
                      data-testid="whatsapp-quote-toggle">
                      <FileText size={12} /> Send quotation
                    </button>
                  )}
                  {canMakeTask && (
                    <button onClick={() => togglePanel("task")}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-md border border-[var(--border)] hover:bg-[var(--surface-2)]"
                      data-testid="whatsapp-task-toggle">
                      <ListTodo size={12} /> Follow-up
                    </button>
                  )}
                </div>
              </div>

              {panel === "link" && canEdit && (
                <LinkPanel conv={conv} onClose={() => setPanel(null)} onLinked={applyConversation} />
              )}
              {panel === "lead" && canMakeLead && !conv.lead_id && (
                <LeadPanel key={conv.id} conv={conv} onClose={() => setPanel(null)} onConverted={applyConversation} />
              )}
              {panel === "task" && canMakeTask && (
                <TaskPanel key={conv.id} conv={conv} onClose={() => setPanel(null)} />
              )}
              {panel === "template" && canReply && (
                <TemplatePanel key={conv.id} conv={conv} onClose={() => setPanel(null)}
                  onSent={(msg) => { addSent(msg, msg.text); setPanel(null); }} />
              )}
              {panel === "quote" && canSendQuote && (
                <QuotePanel key={conv.id} conv={conv} onClose={() => setPanel(null)}
                  onSent={(msg) => addSent(msg, `📎 ${msg.media_file_name}`)} />
              )}

              <div className="flex-1 overflow-y-auto p-4 space-y-2 bg-[var(--surface-2)]/40">
                {detail.messages.length === 0 && (
                  <div className="text-sm text-[var(--ink-3)] text-center py-10">No messages yet.</div>
                )}
                {detail.messages.map((m) => {
                  const mine = m.direction === "outbound";
                  return (
                    <div key={m.id} className={`flex ${mine ? "justify-end" : "justify-start"}`} data-testid="whatsapp-bubble">
                      <div className={`max-w-[70%] px-3 py-2 text-sm whitespace-pre-wrap ${
                        mine
                          ? "bg-[var(--brand)] text-white rounded-2xl rounded-br-sm"
                          : "bg-white border border-[var(--border-light)] text-[var(--ink)] rounded-2xl rounded-bl-sm"}`}>
                        {m.media_type && (
                          <MessageFile m={m} mine={mine} onOpenPdf={setPdfView} canSeeQuotes={canSeeQuotes} />
                        )}
                        {m.text}
                        <div className={`text-[10px] mt-1 ${mine ? "text-white/70" : "text-[var(--ink-3)]"}`}>
                          {fmtRelativeDateTime(m.created_at)}{mine && m.status ? ` · ${m.status}` : ""}
                        </div>
                      </div>
                    </div>
                  );
                })}
                <div ref={bottomRef} />
              </div>

              <div className="border-t border-[var(--border)] p-3">
                {canReply ? (
                  <>
                    {conv.window_open === false && (
                      <div className="mb-2 text-xs text-amber-800 bg-amber-50 rounded-md px-2 py-1.5" data-testid="whatsapp-window-closed">
                        They haven't written in the last 24 hours, so WhatsApp only lets an approved template through.{" "}
                        <button className="underline font-medium" onClick={() => setPanel("template")}>Send a template</button>
                      </div>
                    )}
                    {attachment && (
                      <div className="mb-2 inline-flex max-w-full items-center gap-1.5 px-2 py-1 rounded-md bg-[var(--surface-2)] text-xs text-[var(--ink-2)]"
                        data-testid="whatsapp-attachment">
                        <Paperclip size={12} className="shrink-0" />
                        <span className="truncate">{attachment.name}</span>
                        <button onClick={() => setAttachment(null)} className="p-0.5 rounded hover:bg-[var(--surface-hover)] shrink-0"
                          aria-label="Remove the file" data-testid="whatsapp-attachment-remove"><X size={12} /></button>
                      </div>
                    )}
                    {menu && !attachment && (
                      <div className="mb-2 rounded-md border border-[var(--border)] bg-white p-2" data-testid="whatsapp-menu">
                        <WhatsAppMenuEditor value={menu} onChange={setMenu} compact />
                      </div>
                    )}
                    {quick && (
                      <div className="mb-2 max-h-48 overflow-y-auto rounded-md border border-[var(--border)] bg-white" data-testid="whatsapp-quick-list">
                        {quick.length === 0 && (
                          <div className="px-3 py-2 text-xs text-[var(--ink-3)]">
                            No saved replies yet. An administrator adds them under WhatsApp Campaigns → Team inbox.
                          </div>
                        )}
                        {quick.map((q) => (
                          <button key={q.id} type="button" onClick={() => { setText(q.filled); setQuick(null); }}
                            className="w-full text-left px-3 py-1.5 border-b border-[var(--border-light)] hover:bg-[var(--surface-2)]">
                            <div className="text-xs font-semibold text-[var(--ink)]">{q.title}</div>
                            <div className="text-xs text-[var(--ink-3)] truncate">{q.filled}</div>
                          </button>
                        ))}
                      </div>
                    )}
                    <div className="flex gap-2">
                      <button type="button" onClick={toggleQuick} disabled={sending}
                        className={`px-2.5 rounded-lg border border-[var(--border)] text-[var(--ink-2)] hover:bg-[var(--surface-2)] disabled:opacity-60 ${quick ? "bg-[var(--surface-2)]" : ""}`}
                        aria-label="Saved replies" title="Saved replies" data-testid="whatsapp-quick">
                        <Zap size={15} />
                      </button>
                      <button type="button" onClick={() => setMenu(menu ? null : { kind: "buttons", buttons: [{ title: "" }], footer: "" })} disabled={sending || !!attachment}
                        className={`px-2.5 rounded-lg border border-[var(--border)] text-[var(--ink-2)] hover:bg-[var(--surface-2)] disabled:opacity-60 ${menu ? "bg-[var(--surface-2)]" : ""}`}
                        aria-label="Add buttons or a list" title="Add buttons or a list the customer can tap" data-testid="whatsapp-menu-toggle">
                        <ListChecks size={15} />
                      </button>
                      <input ref={fileRef} type="file" accept={SEND_ACCEPT} onChange={pickFile} className="hidden" data-testid="whatsapp-file-input" />
                      <button onClick={() => fileRef.current?.click()} disabled={sending}
                        className="px-2.5 rounded-lg border border-[var(--border)] text-[var(--ink-2)] hover:bg-[var(--surface-2)] disabled:opacity-60"
                        aria-label="Attach a file" title="Attach a PDF, picture, Excel or Word file" data-testid="whatsapp-attach">
                        <Paperclip size={15} />
                      </button>
                      <input value={text} onChange={(e) => setText(e.target.value)}
                        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
                        placeholder={attachment ? "Add a line to go with the file (optional)" : `Message ${conv.contact_name || conv.phone}`}
                        className="flex-1 min-w-0 border border-[var(--border)] rounded-lg px-3 py-2 text-sm" data-testid="whatsapp-reply-input" />
                      <button onClick={send} disabled={sending} className="btn-primary px-3 disabled:opacity-60" data-testid="whatsapp-reply-send"
                        aria-label={attachment ? "Send the file" : "Send"}>
                        <Send size={15} />
                      </button>
                    </div>
                  </>
                ) : (
                  <div className="text-xs text-[var(--ink-3)] text-center">You don't have permission to reply.</div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
      {pdfView && (
        <PdfPreviewModal path={mediaPath(pdfView)} filename={String(pdfView.media_file_name || "document").replace(/\.pdf$/i, "")}
          onClose={() => setPdfView(null)} />
      )}
    </div>
  );
}

/** The file on a message. A picture shows in the bubble; a voice note plays there; a PDF opens in the preview;
 * anything else is saved to the device. Every one is read through the signed-in API, never from a public address. */
function MessageFile({ m, mine, onOpenPdf, canSeeQuotes }) {
  const [src, setSrc] = useState(null);       // object URL of a picture or a voice note
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const type = baseType(m);
  const picture = (m.media_type === "image" || m.media_type === "sticker") && m.has_file;
  const audio = m.media_type === "audio" && m.has_file;
  const name = m.media_file_name || m.media_type;
  const soft = mine ? "text-white/80" : "text-[var(--ink-3)]";

  const load = async (as) => {
    const { data } = await api.get(mediaPath(m), { skipCache: true, responseType: "blob" });
    // The server sends anything but a checked picture or PDF as a plain download; a voice note is only ever
    // given back to the audio player, under the type WhatsApp reported for it.
    return URL.createObjectURL(as ? new Blob([data], { type: as }) : data);
  };

  useEffect(() => {
    if (!picture) return undefined;
    let url;
    let gone = false;
    load().then((u) => { url = u; if (gone) URL.revokeObjectURL(u); else setSrc(u); }).catch(() => { if (!gone) setFailed(true); });
    return () => { gone = true; if (url) URL.revokeObjectURL(url); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [m.id, picture]);

  useEffect(() => () => { if (!picture && src) URL.revokeObjectURL(src); }, [src, picture]);

  const run = async (work) => {
    if (busy) return;
    setBusy(true);
    try { await work(); }
    catch (e) {
      let detail = "";
      try { detail = JSON.parse(await e.response?.data?.text?.())?.detail || ""; } catch { /* not a JSON answer */ }
      toast.error(detail || "Couldn't open this file");
    } finally { setBusy(false); }
  };
  const save = () => run(() => downloadFile(mediaPath(m), name));
  const play = () => run(async () => setSrc(await load(type.startsWith("audio/") ? type : "audio/ogg")));
  const open = () => (type === "application/pdf" ? onOpenPdf(m) : save());

  return (
    <div className="mb-1" data-testid={`whatsapp-file-${m.id}`}>
      {picture && !failed ? (
        src ? (
          <button onClick={save} className="block" title="Save this picture" aria-label={`Save ${name}`}>
            <img src={src} alt={m.media_caption || name} onError={() => setFailed(true)}
              className="max-h-60 max-w-full rounded-lg bg-white" data-testid="whatsapp-file-image" />
          </button>
        ) : (
          <div className={`h-24 w-40 max-w-full rounded-lg flex items-center justify-center text-xs ${mine ? "bg-white/15" : "bg-[var(--surface-2)]"} ${soft}`}>
            Loading picture…
          </div>
        )
      ) : audio && src ? (
        <audio controls autoPlay src={src} className="max-w-full h-9" data-testid="whatsapp-file-audio" />
      ) : m.has_file ? (
        <button onClick={audio ? play : open} disabled={busy}
          className={`inline-flex max-w-full items-center gap-1.5 px-2 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60 ${
            mine ? "bg-white/15 hover:bg-white/25 text-white" : "bg-[var(--surface-2)] hover:bg-[var(--surface-hover)] text-[var(--ink)]"}`}
          data-testid="whatsapp-file-open">
          {audio ? <Mic size={13} className="shrink-0" /> : type === "application/pdf"
            ? <FileText size={13} className="shrink-0" /> : <Download size={13} className="shrink-0" />}
          <span className="truncate">{busy ? "Opening…" : audio ? "Play voice note" : name}</span>
        </button>
      ) : (
        <div className={`flex items-center gap-1.5 text-xs ${soft}`}>
          <Paperclip size={12} className="shrink-0" /> <span className="truncate">{name}</span> <span>(no copy kept)</span>
        </div>
      )}
      {m.media_caption && <div className="mt-1">{m.media_caption}</div>}
      {m.ref_type === "quote" && m.ref_id && canSeeQuotes && (
        <Link to={`/quotes/ws/${m.ref_id}`} className={`mt-1 inline-flex items-center gap-0.5 text-xs underline ${soft}`}
          data-testid="whatsapp-file-quote">
          Open the quotation <ExternalLink size={10} />
        </Link>
      )}
    </div>
  );
}

/** Send one of this person's quotations as a PDF: the same file Preview / Export downloads. */
function QuotePanel({ conv, onClose, onSent }) {
  const [quotes, setQuotes] = useState(null);   // null = loading
  const [note, setNote] = useState("");
  const [sendingId, setSendingId] = useState("");

  useEffect(() => {
    let gone = false;
    api.get(`/whatsapp/conversations/${conv.id}/quotations`, { skipCache: true })
      .then(({ data }) => { if (!gone) setQuotes(data || []); })
      .catch(() => { if (!gone) setQuotes([]); });
    return () => { gone = true; };
  }, [conv.id, conv.customer_id, conv.lead_id]);

  const send = async (q) => {
    if (sendingId) return;
    setSendingId(q.id);
    try {
      const { data } = await api.post(`/whatsapp/conversations/${conv.id}/quotation`, { quote_id: q.id, caption: note.trim() });
      onSent(data);
      toast.success(`Quotation ${q.display_no || q.quote_no} sent`);
      onClose();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not send the quotation");
    } finally {
      setSendingId("");
    }
  };

  return (
    <div className="border-b border-[var(--border)] bg-[var(--surface)] p-3 space-y-2" data-testid="whatsapp-quote-panel">
      <div className="flex items-center justify-between">
        <div className="text-xs font-semibold text-[var(--ink-2)]">Send a quotation as a PDF</div>
        <button onClick={onClose} className="p-1 rounded-md hover:bg-[var(--surface-2)]" aria-label="Close"><X size={14} /></button>
      </div>
      {quotes === null ? (
        <div className="text-xs text-[var(--ink-3)]">Looking for quotations…</div>
      ) : quotes.length === 0 ? (
        <div className="text-xs text-[var(--ink-3)]">
          No quotations for this person yet. Link the conversation to their customer or lead, or make the quotation first.
        </div>
      ) : (
        <>
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="A line to go with it (optional)" maxLength={1000}
            className="w-full px-2.5 py-1.5 text-sm border border-[var(--border)] rounded-lg" data-testid="whatsapp-quote-note" />
          <div className="border border-[var(--border)] rounded-lg max-h-48 overflow-y-auto divide-y divide-[var(--border-light)]">
            {quotes.map((q) => (
              <div key={q.id} className="flex items-center gap-2 px-2.5 py-1.5" data-testid={`whatsapp-quote-${q.id}`}>
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-medium text-[var(--ink)] truncate">{q.display_no || q.quote_no || "Quotation"}</div>
                  <div className="text-xs text-[var(--ink-3)] truncate">
                    {[q.division, q.date ? fmtDate(q.date) : "", inrFull(q.grand_total), q.stage].filter(Boolean).join(" · ")}
                  </div>
                </div>
                <button onClick={() => send(q)} disabled={!!sendingId} className="btn-primary px-3 py-1.5 text-xs disabled:opacity-60 shrink-0"
                  data-testid={`whatsapp-quote-send-${q.id}`}>
                  {sendingId === q.id ? "Sending…" : "Send"}
                </button>
              </div>
            ))}
          </div>
        </>
      )}
      <div className="text-[11px] text-[var(--ink-3)]">Goes to {conv.phone} as the PDF from Preview / Export.</div>
    </div>
  );
}

function LinkPanel({ conv, onClose, onLinked }) {
  const [tab, setTab] = useState(conv.lead_id ? "lead" : "customer");
  const [customerId, setCustomerId] = useState(conv.customer_id || "");
  const [projectId, setProjectId] = useState(conv.project_id || "");
  const [leadQuery, setLeadQuery] = useState("");
  const [leads, setLeads] = useState([]);
  const [leadId, setLeadId] = useState(conv.lead_id || "");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (tab !== "lead" || leads.length) return;
    api.get("/leads").then(({ data }) => setLeads(data || [])).catch(() => setLeads([]));
  }, [tab]); // eslint-disable-line react-hooks/exhaustive-deps

  const leadMatches = leadQuery.trim()
    ? leads.filter((l) => matchesSearch(leadQuery, [l.name, l.phone], [l.phone])).slice(0, 20)
    : [];

  const save = async () => {
    const payload = tab === "customer" ? { customer_id: customerId, project_id: projectId } : { lead_id: leadId };
    if (!payload.customer_id && !payload.project_id && !payload.lead_id) { toast.error("Pick something to link first"); return; }
    setSaving(true);
    try {
      const { data } = await api.put(`/whatsapp/conversations/${conv.id}/link`, payload);
      onLinked(data);
      toast.success("Conversation linked");
      onClose();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not link this conversation");
    } finally {
      setSaving(false);
    }
  };

  const unlink = async () => {
    try {
      const { data } = await api.put(`/whatsapp/conversations/${conv.id}/unlink`, {});
      onLinked(data);
      toast.success("Conversation unlinked");
      onClose();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not unlink this conversation");
    }
  };

  return (
    <div className="border-b border-[var(--border)] bg-[var(--surface)] p-3 space-y-2.5" data-testid="whatsapp-link-panel">
      <div className="flex items-center justify-between">
        <div className="flex gap-1">
          <button onClick={() => setTab("customer")}
            className={`px-2.5 py-1 text-xs font-semibold rounded-md ${tab === "customer" ? "bg-[var(--brand-soft)] text-[var(--brand)]" : "text-[var(--ink-2)]"}`}>
            Customer / Project
          </button>
          <button onClick={() => setTab("lead")}
            className={`px-2.5 py-1 text-xs font-semibold rounded-md ${tab === "lead" ? "bg-[var(--brand-soft)] text-[var(--brand)]" : "text-[var(--ink-2)]"}`}>
            Lead
          </button>
        </div>
        <button onClick={onClose} className="p-1 rounded-md hover:bg-[var(--surface-2)]" aria-label="Close"><X size={14} /></button>
      </div>

      {tab === "customer" ? (
        <CustomerProjectPicker customerId={customerId} projectId={projectId} compact
          onChange={({ customer, project }) => { setCustomerId(customer?.id || ""); setProjectId(project?.id || ""); }}
          testid="whatsapp-link-cpp" />
      ) : (
        <div>
          <input value={leadQuery} onChange={(e) => setLeadQuery(e.target.value)} placeholder="Search leads by name or phone…"
            className="w-full px-2.5 py-1.5 text-sm border border-[var(--border)] rounded-lg mb-1.5" data-testid="whatsapp-lead-search" />
          {leadMatches.length > 0 && (
            <div className="border border-[var(--border)] rounded-lg max-h-40 overflow-y-auto">
              {leadMatches.map((l) => (
                <button key={l.id} type="button" onClick={() => { setLeadId(l.id); setLeadQuery(l.name); }}
                  className={`w-full text-left px-2.5 py-1.5 text-sm hover:bg-[var(--surface-2)] ${leadId === l.id ? "bg-[var(--brand-soft)]" : ""}`}>
                  {l.name} <span className="text-[var(--ink-3)] text-xs">{l.phone}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="flex items-center justify-between gap-2 pt-1">
        <button onClick={unlink} className="inline-flex items-center gap-1 text-xs text-[var(--danger)] hover:underline" data-testid="whatsapp-unlink">
          <Unlink size={12} /> Unlink
        </button>
        <button onClick={save} disabled={saving} className="btn-primary px-3 py-1.5 text-xs disabled:opacity-60" data-testid="whatsapp-link-save">
          {saving ? "Saving…" : "Save link"}
        </button>
      </div>
    </div>
  );
}

/** "WhatsApp 1234" (an unknown number's Visitor) or the bare number is a
 * placeholder, not a name — the lead form starts blank for those. */
function knownName(conv) {
  const n = (conv.contact_name || "").trim();
  return !n || n === conv.phone || /^WhatsApp \d+$/.test(n) ? "" : n;
}

function LeadPanel({ conv, onClose, onConverted }) {
  const [name, setName] = useState(knownName(conv));
  const [saving, setSaving] = useState(false);

  const save = async () => {
    if (saving) return;
    if (!name.trim()) { toast.error("Type the customer's name first"); return; }
    setSaving(true);
    try {
      const { data } = await api.post(`/whatsapp/conversations/${conv.id}/convert-to-lead`, { name: name.trim() });
      onConverted(data.conversation);
      toast.success(`Lead ready: ${data.lead.name}`);
      onClose();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not make a lead from this conversation");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="border-b border-[var(--border)] bg-[var(--surface)] p-3 space-y-2" data-testid="whatsapp-lead-panel">
      <div className="flex items-center justify-between">
        <div className="text-xs font-semibold text-[var(--ink-2)]">Make this enquiry a lead</div>
        <button onClick={onClose} className="p-1 rounded-md hover:bg-[var(--surface-2)]" aria-label="Close"><X size={14} /></button>
      </div>
      <div className="flex flex-wrap gap-2">
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Customer's name"
          onKeyDown={(e) => { if (e.key === "Enter") save(); }}
          className="flex-1 min-w-[10rem] px-2.5 py-1.5 text-sm border border-[var(--border)] rounded-lg" data-testid="whatsapp-lead-name" />
        <button onClick={save} disabled={saving} className="btn-primary px-3 py-1.5 text-xs disabled:opacity-60" data-testid="whatsapp-lead-save">
          {saving ? "Saving…" : "Make lead"}
        </button>
      </div>
      <div className="text-[11px] text-[var(--ink-3)]">
        Uses {conv.phone}. If a lead already has this number, the conversation is linked to it instead of making a second one.
      </div>
    </div>
  );
}

function TaskPanel({ conv, onClose }) {
  const who = knownName(conv) || conv.phone;
  const [title, setTitle] = useState(`Follow up with ${who}`);
  const [dueDate, setDueDate] = useState(todayIST());
  const [dueTime, setDueTime] = useState("");
  const [assignee, setAssignee] = useState(conv.assigned_to || "");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  const save = async () => {
    if (saving) return;
    if (!title.trim()) { toast.error("Write what is to be done"); return; }
    setSaving(true);
    try {
      await api.post(`/whatsapp/conversations/${conv.id}/tasks`, {
        title: title.trim(), due_date: dueDate, due_time: dueTime, remind_minutes: dueTime ? 15 : null,
        assigned_to: assignee, notes: notes.trim(),
      });
      toast.success("Follow-up task added");
      onClose();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not add the task");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="border-b border-[var(--border)] bg-[var(--surface)] p-3 space-y-2" data-testid="whatsapp-task-panel">
      <div className="flex items-center justify-between">
        <div className="text-xs font-semibold text-[var(--ink-2)]">Follow-up task</div>
        <button onClick={onClose} className="p-1 rounded-md hover:bg-[var(--surface-2)]" aria-label="Close"><X size={14} /></button>
      </div>
      <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="What needs doing?"
        className="w-full px-2.5 py-1.5 text-sm border border-[var(--border)] rounded-lg" data-testid="whatsapp-task-title" />
      <div className="flex flex-wrap gap-2">
        <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} aria-label="Due date"
          className="px-2 py-1.5 text-sm border border-[var(--border)] rounded-lg" data-testid="whatsapp-task-date" />
        <input type="time" value={dueTime} onChange={(e) => setDueTime(e.target.value)} aria-label="Time (optional)"
          className="px-2 py-1.5 text-sm border border-[var(--border)] rounded-lg" data-testid="whatsapp-task-time" />
        <div className="w-44">
          <StaffPicker value={assignee} onChange={setAssignee} placeholder="Assign to…" testId="whatsapp-task-assign" />
        </div>
      </div>
      <input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Notes (optional)"
        className="w-full px-2.5 py-1.5 text-sm border border-[var(--border)] rounded-lg" data-testid="whatsapp-task-notes" />
      <div className="flex items-center justify-between gap-2">
        <div className="text-[11px] text-[var(--ink-3)]">
          {dueTime ? "A reminder pops up 15 minutes before." : "Add a time to get a reminder."}
        </div>
        <button onClick={save} disabled={saving} className="btn-primary px-3 py-1.5 text-xs disabled:opacity-60" data-testid="whatsapp-task-save">
          {saving ? "Saving…" : "Add task"}
        </button>
      </div>
    </div>
  );
}

/** WhatsApp's 24-hour rule: a free reply can go only within 24 hours of the customer's last message; after that,
 * only an approved template. */
function WindowBadge({ conv }) {
  if (conv.window_open === undefined) return null;
  if (!conv.window_open) {
    return (
      <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-amber-50 text-amber-700" data-testid="whatsapp-window">
        <Clock size={10} /> Template only
      </span>
    );
  }
  const left = Math.max(0, new Date(conv.window_closes_at).getTime() - Date.now());
  const hours = Math.floor(left / 3600000);
  const mins = Math.floor((left % 3600000) / 60000);
  return (
    <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[var(--moss-soft,#eafaf1)] text-[var(--color-success,#0a8a4a)]"
      title="A free reply can go until the 24 hours since their last message run out" data-testid="whatsapp-window">
      <Clock size={10} /> Reply window {hours ? `${hours}h ` : ""}{mins}m left
    </span>
  );
}

/** Labels on a conversation (sofa, site-visit, hot …), used to filter the Inbox and to pick a broadcast list. */
function TagEditor({ tags, disabled, onChange }) {
  const [adding, setAdding] = useState(false);
  const [text, setText] = useState("");
  const add = () => {
    const t = text.trim().toLowerCase().replace(/^#/, "").replace(/\s+/g, "-");
    setText("");
    setAdding(false);
    if (t && !tags.includes(t)) onChange([...tags, t]);
  };
  return (
    <span className="inline-flex flex-wrap items-center gap-1" data-testid="whatsapp-tags">
      {tags.map((t) => (
        <span key={t} className="inline-flex items-center gap-0.5 text-[10px] px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)]">
          #{t}
          {!disabled && (
            <button onClick={() => onChange(tags.filter((x) => x !== t))} aria-label={`Remove tag ${t}`} className="hover:text-red-600"><X size={9} /></button>
          )}
        </span>
      ))}
      {!disabled && (adding ? (
        <input autoFocus value={text} onChange={(e) => setText(e.target.value)} onBlur={add} maxLength={30}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } if (e.key === "Escape") { setText(""); setAdding(false); } }}
          className="w-24 px-1 py-0 text-[11px] border border-[var(--border)] rounded" aria-label="New tag" data-testid="whatsapp-tag-input" />
      ) : (
        <button onClick={() => setAdding(true)} className="inline-flex items-center gap-0.5 text-[10px] text-[var(--ink-3)] hover:text-[var(--brand)]"
          data-testid="whatsapp-tag-add">
          <Tag size={10} /> Tag
        </button>
      ))}
    </span>
  );
}

/** Send an approved template message: the way to write first, or after the 24-hour reply window has closed. */
function TemplatePanel({ conv, onClose, onSent }) {
  const [data, setData] = useState(null);
  const [templateId, setTemplateId] = useState("");
  const [values, setValues] = useState([]);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    api.get("/whatsapp/wa-templates").then(({ data: d }) => {
      setData(d);
      const first = (d.templates || []).find((t) => t.usable && (!conv.opted_out || t.category !== "MARKETING"));
      if (first) setTemplateId(first.id);
    }).catch(() => setData({ templates: [] }));
  }, [conv.opted_out]);

  const usable = (data?.templates || []).filter((t) => t.usable);
  const tpl = usable.find((t) => t.id === templateId);
  useEffect(() => {
    const who = knownName(conv);
    setValues(Array.from({ length: tpl?.params || 0 }, (_, i) => (i === 0 && who ? who.split(" ")[0] : "")));
  }, [tpl, conv]);
  const blocked = tpl && conv.opted_out && tpl.category === "MARKETING";
  const preview = tpl ? String(tpl.body || "").replace(/\{\{\s*(\d+)\s*\}\}/g, (m, n) => values[Number(n) - 1] || m) : "";

  const send = async () => {
    if (!tpl || sending || blocked) return;
    if (values.some((v) => !v.trim())) { toast.error("Fill every field of the template"); return; }
    setSending(true);
    try {
      const { data: msg } = await api.post(`/whatsapp/conversations/${conv.id}/template`, { template_id: tpl.id, values });
      toast.success("Template sent");
      onSent(msg);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not send the template");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="border-b border-[var(--border)] bg-[var(--surface)] p-3 space-y-2" data-testid="whatsapp-template-panel">
      <div className="flex items-center justify-between">
        <div className="text-xs font-semibold text-[var(--ink-2)]">Send a template message</div>
        <button onClick={onClose} className="p-1 rounded-md hover:bg-[var(--surface-2)]" aria-label="Close"><X size={14} /></button>
      </div>
      {!data ? <div className="text-xs text-[var(--ink-3)]">Loading…</div> : usable.length === 0 ? (
        <div className="text-xs text-[var(--ink-3)]">
          No approved templates yet. An administrator adds them under <Link to="/whatsapp/campaigns?tab=templates" className="text-[var(--brand)] underline">WhatsApp Campaigns → Templates</Link>.
        </div>
      ) : (
        <>
          <select value={templateId} onChange={(e) => setTemplateId(e.target.value)} aria-label="Template"
            className="w-full px-2 py-1.5 text-sm border border-[var(--border)] rounded-lg bg-white" data-testid="whatsapp-template-select">
            {usable.map((t) => <option key={t.id} value={t.id}>{t.name} · {String(t.category || "").toLowerCase()} · {t.language}</option>)}
          </select>
          {values.map((v, i) => (
            <input key={i} value={v} onChange={(e) => setValues((all) => all.map((x, j) => (j === i ? e.target.value : x)))}
              placeholder={`{{${i + 1}}}`} aria-label={`Field ${i + 1}`}
              className="w-full px-2.5 py-1.5 text-sm border border-[var(--border)] rounded-lg" data-testid={`whatsapp-template-field-${i}`} />
          ))}
          {tpl && <div className="rounded-lg bg-[#e7fbe6] px-3 py-2 text-sm whitespace-pre-wrap">{preview}</div>}
          {blocked && <div className="text-xs text-red-700">They replied STOP, so offers (Marketing) can't go to them. Pick a Utility template.</div>}
          <div className="flex justify-end">
            <button onClick={send} disabled={sending || !tpl || blocked} className="btn-primary px-3 py-1.5 text-sm disabled:opacity-60"
              data-testid="whatsapp-template-send">
              {sending ? "Sending…" : "Send template"}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
