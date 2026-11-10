import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Topbar from "@/components/Topbar";
import StaffPicker from "@/components/StaffPicker";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import api, { formatApiError } from "@/lib/api";
import { fmtRelativeDateTime } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { toast } from "sonner";
import { Send, Link2, Unlink, Search, Image as ImageIcon, X, ExternalLink, ChevronLeft } from "lucide-react";

const POLL_MS = 15000;

const STATUSES = ["open", "pending", "resolved"];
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
  const { canDo } = useAuth();
  const { divisions } = useTenantConfig();
  const canEdit = canDo("whatsapp", "edit");
  const canReply = canDo("whatsapp", "create");

  const [rows, setRows] = useState([]);
  const [search, setSearch] = useState("");
  const [fStatus, setFStatus] = useState("");
  const [fDivision, setFDivision] = useState("");
  const [fAssignee, setFAssignee] = useState("");
  const [activeId, setActiveId] = useState(null);
  const [detail, setDetail] = useState(null); // { conversation, messages }
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [showLink, setShowLink] = useState(false);
  const bottomRef = useRef(null);

  const loadRows = async () => {
    const params = {};
    if (fStatus) params.status = fStatus;
    if (fDivision) params.division = fDivision;
    if (fAssignee) params.assigned_to = fAssignee;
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
  }, [fStatus, fDivision, fAssignee, search]);

  useEffect(() => {
    if (!activeId) { setDetail(null); return; }
    loadDetail(activeId);
    const t = setInterval(() => loadDetail(activeId), POLL_MS);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId]);

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [detail?.messages?.length]);

  const assignees = useMemo(() => [...new Set(rows.map((r) => r.assigned_to).filter(Boolean))].sort(), [rows]);

  const openConversation = (id) => { setActiveId(id); setShowLink(false); };

  const patchConversation = async (patch) => {
    if (!activeId) return;
    try {
      const { data } = await api.put(`/whatsapp/conversations/${activeId}`, patch);
      setDetail((d) => (d ? { ...d, conversation: data } : d));
      setRows((p) => p.map((r) => (r.id === activeId ? { ...r, ...data } : r)));
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not update the conversation");
    }
  };

  const send = async () => {
    const body = text.trim();
    if (!body || !activeId || sending) return;
    setSending(true);
    try {
      const { data: msg } = await api.post(`/whatsapp/conversations/${activeId}/messages`, { text: body });
      setDetail((d) => (d ? { ...d, messages: [...d.messages, msg] } : d));
      setRows((p) => p.map((r) => (r.id === activeId ? { ...r, last_message_text: body, last_message_at: msg.created_at } : r)));
      setText("");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not send the message");
    } finally {
      setSending(false);
    }
  };

  const conv = detail?.conversation;

  return (
    <div className="flex flex-col h-screen">
      <Topbar title="WhatsApp Inbox" subtitle={`${rows.length} conversation${rows.length === 1 ? "" : "s"}`} />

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
            {assignees.length > 0 && (
              <select value={fAssignee} onChange={(e) => setFAssignee(e.target.value)} aria-label="Filter by assignee"
                className="w-full px-1.5 py-1 text-xs border border-[var(--border)] rounded-md bg-white" data-testid="whatsapp-filter-assignee">
                <option value="">Anyone assigned</option>
                {assignees.map((a) => <option key={a} value={a}>{a}</option>)}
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
                  </div>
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
                    {conv.phone}
                    <span className="text-[var(--ink-3)]">·</span>
                    <span>{linkLabel(conv)}</span>
                    {(conv.customer_id || conv.lead_id || conv.project_id) && (
                      <Link to={conv.customer_id ? `/customers/${conv.customer_id}` : conv.project_id ? `/projects/${conv.project_id}` : "/leads"}
                        className="inline-flex items-center gap-0.5 text-[var(--brand)] hover:underline" data-testid="whatsapp-open-linked">
                        Open <ExternalLink size={10} />
                      </Link>
                    )}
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
                    <button onClick={() => setShowLink((v) => !v)}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-md border border-[var(--border)] hover:bg-[var(--surface-2)]"
                      data-testid="whatsapp-link-toggle">
                      <Link2 size={12} /> Link
                    </button>
                  )}
                </div>
              </div>

              {showLink && canEdit && (
                <LinkPanel conv={conv} onClose={() => setShowLink(false)}
                  onLinked={(updated) => { setDetail((d) => ({ ...d, conversation: updated })); setRows((p) => p.map((r) => (r.id === updated.id ? { ...r, ...updated } : r))); }} />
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
                          <div className={`flex items-center gap-1.5 text-xs mb-1 ${mine ? "text-white/80" : "text-[var(--ink-3)]"}`}>
                            <ImageIcon size={12} /> {m.media_type}{m.media_caption ? `: ${m.media_caption}` : ""}
                          </div>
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
                  <div className="flex gap-2">
                    <input value={text} onChange={(e) => setText(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
                      placeholder={`Message ${conv.contact_name || conv.phone}`}
                      className="flex-1 border border-[var(--border)] rounded-lg px-3 py-2 text-sm" data-testid="whatsapp-reply-input" />
                    <button onClick={send} disabled={sending} className="btn-primary px-3 disabled:opacity-60" data-testid="whatsapp-reply-send">
                      <Send size={15} />
                    </button>
                  </div>
                ) : (
                  <div className="text-xs text-[var(--ink-3)] text-center">You don't have permission to reply.</div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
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
    ? leads.filter((l) => (l.name || "").toLowerCase().includes(leadQuery.toLowerCase()) || String(l.phone || "").includes(leadQuery)).slice(0, 20)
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
