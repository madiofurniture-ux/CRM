import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { ClipboardList, Plus, Send, Undo2, CheckCircle2, XCircle, Ban, ArrowLeft, Search, PackagePlus, Users } from "lucide-react";
import Topbar from "@/components/Topbar";
import Dialog from "@/components/ui/Dialog";
import EmptyState from "@/components/EmptyState";
import StaffPicker from "@/components/StaffPicker";
import { Skeleton } from "@/components/ui/skeleton";
import api from "@/lib/api";
import { fmtDate, inr } from "@/lib/format";
import { newRequestId } from "@/lib/requestId";
import { useAuth } from "@/context/AuthContext";

/**
 * Stock Counts (docs/STOCK_FLOW.md "Stock counts"): count the shelves against the CRM. A count sheet goes Draft
 * (counting) -> Counted (sent for approval) -> Approved / Rejected. Each number typed is saved when the box is left,
 * with the CRM's own stock at that moment; approving (someone other than the counter, inventory "approve") posts only
 * the differences as Adjustments on the Stock Ledger. GET/POST /stock-counts, PUT /stock-counts/{id}/lines,
 * POST /stock-counts/{id}/stage.
 */
const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm";
const TONE = {
  Draft: "bg-[var(--brand-soft)] text-[var(--brand-hover)]",
  Counted: "bg-[var(--warn-soft)] text-[var(--warn)]",
  Approved: "bg-[var(--moss-soft)] text-[var(--moss)]",
  Rejected: "bg-[var(--danger-soft)] text-[var(--danger)]",
  Cancelled: "bg-[var(--surface-2)] text-[var(--ink-2)]",
};
const STATUS_TEXT = { Draft: "Counting", Counted: "Waiting for approval" };

const errText = (e, fallback) => {
  const d = e?.response?.data?.detail;
  return typeof d === "string" ? d : d?.message || fallback;
};

function Status({ status }) {
  return <span className={`inline-flex px-2 py-0.5 rounded-full text-[11px] font-medium ${TONE[status] || TONE.Draft}`}
    data-testid="sc-status">{STATUS_TEXT[status] || status}</span>;
}

const signed = (n) => (n > 0 ? `+${n}` : `${n}`);
const money = (v) => (v < 0 ? `−${inr(-v)}` : inr(v));

export default function StockCounts() {
  const { user, canDo } = useAuth();
  const [rows, setRows] = useState(null);
  const [show, setShow] = useState("open");
  const [openId, setOpenId] = useState(null);
  const [creating, setCreating] = useState(false);
  const canEdit = canDo("inventory", "edit");

  const load = useCallback(() => api.get("/stock-counts", { params: { status: show }, skipCache: true })
    .then(({ data }) => setRows(data)).catch(() => { setRows([]); toast.error("Couldn't load stock counts"); }), [show]);
  useEffect(() => { load(); }, [load]);

  if (openId) return <CountSheet id={openId} onBack={() => { setOpenId(null); load(); }} />;

  return (
    <>
      <Topbar title="Stock Counts" subtitle="Count the shelves; the stock is corrected once someone approves" />
      <div className="p-4 md:p-6 space-y-4 max-w-5xl" data-testid="sc-page">
        <p className="text-sm text-[var(--ink-2)]">
          Make a count sheet for a floor or a category, type how many you find of each item, then send it for approval.
          The CRM remembers its own number at the moment you count, so approving corrects only the difference found and
          never undoes a sale made since.
        </p>
        {user?.role === "admin" && <CountApprover />}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden" role="group" aria-label="Show">
            {[["open", "Open"], ["all", "All"]].map(([k, l]) => (
              <button key={k} onClick={() => setShow(k)} aria-pressed={show === k} data-testid={`sc-show-${k}`}
                className={`px-3 py-2 text-sm ${show === k ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>{l}</button>
            ))}
          </div>
          {canEdit && (
            <button className="btn-primary" onClick={() => setCreating(true)} data-testid="sc-new"><Plus size={15} /> New count</button>
          )}
        </div>

        {rows === null ? (
          <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16 w-full" />)}</div>
        ) : rows.length === 0 ? (
          <EmptyState icon={ClipboardList} title={show === "open" ? "No counts in progress" : "No stock counts yet"}
            hint="Start a count for one floor or category at a time." />
        ) : (
          <div className="space-y-2">
            {rows.map((c) => {
              const s = c.summary || {};
              return (
                <button key={c.id} onClick={() => setOpenId(c.id)} data-testid={`sc-row-${c.id}`}
                  className="w-full text-left bg-white border border-[var(--border)] rounded-xl p-3 sm:p-4 hover:border-[var(--brand)]">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                        <span className="font-mono">{c.count_no}</span><span>{c.title}</span>
                      </div>
                      <div className="text-sm text-[var(--ink-2)]">
                        {s.counted} of {s.lines} counted{s.with_difference ? ` · ${s.with_difference} different` : ""}
                      </div>
                      <div className="text-xs text-[var(--ink-3)]">
                        {fmtDate(c.date)} · Counting: {c.assigned_to || "—"}{c.approver ? ` · Approves: ${c.approver}` : ""}
                      </div>
                    </div>
                    <Status status={c.status} />
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>
      {creating && <NewCountDialog onClose={() => setCreating(false)}
        onMade={(c) => { setCreating(false); setOpenId(c.id); }} />}
    </>
  );
}

function NewCountDialog({ onClose, onMade }) {
  const [facets, setFacets] = useState({ floors: [], categories: [] });
  const [f, setF] = useState({ title: "", location: "", category: "", assigned_to: "", approver: "" });
  const [requestId] = useState(newRequestId);       // one per opened form, kept on a retry
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.get("/inventory/lookup/facets").then(({ data }) => setFacets({ floors: data.floors || [], categories: data.categories || [] }))
      .catch(() => {});
  }, []);
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e?.target ? e.target.value : e || "" }));
  const make = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/stock-counts", { ...f, request_id: requestId });
      if (data.skipped?.length) toast.message(`${data.skipped.length} item(s) are already on another open count and were left out`);
      onMade(data);
    } catch (e) { toast.error(errText(e, "Couldn't start the count")); } finally { setBusy(false); }
  };
  return (
    <Dialog title="New stock count" onClose={onClose} size="sm"
      footer={<><button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" onClick={make} disabled={busy} data-testid="sc-create">Start counting</button></>}>
      <div className="space-y-3">
        <div><label className={lbl} htmlFor="sc-floor">Floor or place</label>
          <select id="sc-floor" value={f.location} onChange={set("location")} className={input} data-testid="sc-floor">
            <option value="">Everywhere</option>
            {facets.floors.map((x) => <option key={x} value={x}>{x}</option>)}
          </select></div>
        <div><label className={lbl} htmlFor="sc-cat">Category</label>
          <select id="sc-cat" value={f.category} onChange={set("category")} className={input} data-testid="sc-category">
            <option value="">All categories</option>
            {facets.categories.map((x) => <option key={x} value={x}>{x}</option>)}
          </select></div>
        <div><label className={lbl} htmlFor="sc-title">Name (optional)</label>
          <input id="sc-title" value={f.title} onChange={set("title")} className={input} placeholder="e.g. Ground floor, October" /></div>
        <div><span className={lbl}>Who counts</span>
          <StaffPicker value={f.assigned_to} onChange={set("assigned_to")} placeholder="You" testId="sc-counter" /></div>
        <div><span className={lbl}>Who approves</span>
          <StaffPicker value={f.approver} onChange={set("approver")} placeholder="The usual approver" testId="sc-approver" /></div>
      </div>
    </Dialog>
  );
}

/** The count sheet: counting on a phone, then the review, approval or rejection. */
function CountSheet({ id, onBack }) {
  const { user, canDo } = useAuth();
  const [sc, setSc] = useState(null);
  const [typed, setTyped] = useState({});           // inventory_id -> what is in the box
  const [q, setQ] = useState("");
  const [onlyOpen, setOnlyOpen] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [approving, setApproving] = useState(false);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);

  const take = (data) => {
    setSc(data);
    setTyped(Object.fromEntries(data.lines.map((l) => [l.inventory_id, l.counted_qty ?? ""])));
  };
  const load = useCallback(() => api.get(`/stock-counts/${id}`, { skipCache: true }).then(({ data }) => take(data))
    .catch((e) => { toast.error(errText(e, "Couldn't open the count")); onBack(); }), [id, onBack]);
  useEffect(() => { load(); }, [load]);

  const lines = useMemo(() => {
    if (!sc) return [];
    const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return sc.lines.filter((l) => (!onlyOpen || l.counted_qty == null)
      && words.every((w) => `${l.sku} ${l.name} ${l.location}`.toLowerCase().includes(w)));
  }, [sc, q, onlyOpen]);

  if (!sc) return <div className="p-6"><Skeleton className="h-40 w-full" /></div>;

  const s = sc.summary;
  const draft = sc.status === "Draft";
  const canEdit = canDo("inventory", "edit");
  const counted = new Set([...(sc.lines.map((l) => l.counted_by_id)), sc.submitted_by_id].filter(Boolean));
  const mayDecide = sc.status === "Counted" && canDo("inventory", "approve") && (user?.role === "admin" || !counted.has(user?.id));
  const diffs = sc.lines.filter((l) => l.difference);
  const shortValue = diffs.reduce((a, l) => a + Math.min(l.difference_value || 0, 0), 0);
  const overValue = diffs.reduce((a, l) => a + Math.max(l.difference_value || 0, 0), 0);

  const saveLines = async (rows, quiet) => {
    try { take((await api.put(`/stock-counts/${id}/lines`, { lines: rows })).data); return true; }
    catch (e) { toast.error(errText(e, "Couldn't save that count")); if (!quiet) load(); return false; }
  };
  const saveOne = (l) => {
    const now = typed[l.inventory_id];
    if (String(now ?? "") === String(l.counted_qty ?? "")) return;
    saveLines([{ inventory_id: l.inventory_id, counted_qty: now }]);
  };
  const move = async (stage, extra = {}) => {
    setBusy(true);
    try {
      take((await api.post(`/stock-counts/${id}/stage`, { stage, ...extra })).data);
      toast.success({ Counted: "Sent for approval", Draft: "Back to counting", Approved: "Approved: stock corrected",
        Rejected: "Rejected", Cancelled: "Count cancelled" }[stage]);
      return true;
    } catch (e) { toast.error(errText(e, "Couldn't do that")); load(); return false; } finally { setBusy(false); }
  };

  return (
    <>
      <Topbar title={`Stock count ${sc.count_no}`} subtitle={sc.title} />
      <div className="p-4 md:p-6 space-y-4 max-w-4xl" data-testid="sc-sheet">
        <button className="btn-ghost" onClick={onBack} data-testid="sc-back"><ArrowLeft size={15} /> All counts</button>
        <section className="bg-white border border-[var(--border)] rounded-xl p-3 sm:p-4 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Status status={sc.status} />
            <span className="text-xs text-[var(--ink-3)]">Counting: {sc.assigned_to || "—"} · Approves: {sc.approver || "anyone allowed"}</span>
          </div>
          <div className="text-sm" data-testid="sc-summary">
            <b>{s.counted}</b> of {s.lines} counted · <b>{s.with_difference}</b> different
            {s.short ? <> · <span className="text-[var(--danger)]">{s.short} short</span></> : null}
            {s.over ? <> · <span className="text-[var(--moss)]">{s.over} extra</span></> : null}
            {s.difference_value != null && s.with_difference ? (
              <div className="text-xs text-[var(--ink-3)]" data-testid="sc-values">
                At landing price: {[shortValue && `short ${inr(-shortValue)}`, overValue && `extra ${inr(overValue)}`].filter(Boolean).join(" · ")}
              </div>
            ) : null}
          </div>
          {sc.status === "Rejected" && <div className="text-sm text-[var(--danger)]">Rejected by {sc.rejected_by}: {sc.reject_reason}</div>}
          {sc.status === "Approved" && (
            <div className="text-sm text-[var(--moss)]" data-testid="sc-approved">
              Approved by {sc.approved_by}{sc.self_approved ? " (their own count)" : ""}.{" "}
              {sc.adjustments?.length ? <>{sc.adjustments.length} adjustment(s) on the <Link className="underline" to="/stock-ledger">Stock Ledger</Link>.</> : "Nothing needed correcting."}
              {sc.not_adjusted?.length ? <span className="text-[var(--danger)]"> Not found any more: {sc.not_adjusted.join(", ")}.</span> : null}
            </div>
          )}
          <div className="flex flex-wrap gap-2 pt-1">
            {draft && canEdit && <>
              <button className="btn-primary" disabled={busy || !s.counted} onClick={() => move("Counted")} data-testid="sc-send"><Send size={15} /> Send for approval</button>
              <button className="btn-ghost" onClick={() => setAdding(true)} data-testid="sc-add"><PackagePlus size={15} /> Add an item found</button>
            </>}
            {sc.status === "Counted" && mayDecide && <>
              <button className="btn-primary" disabled={busy} onClick={() => setApproving(true)} data-testid="sc-approve"><CheckCircle2 size={15} /> Approve</button>
              <button className="btn-ghost" disabled={busy} onClick={() => setRejecting(true)} data-testid="sc-reject"><XCircle size={15} /> Reject</button>
            </>}
            {sc.status === "Counted" && !mayDecide && (
              <span className="text-xs text-[var(--ink-3)] self-center" data-testid="sc-waiting">
                {canDo("inventory", "approve") ? "You counted this one, so someone else approves it." : "Waiting for someone allowed to approve stock counts."}
              </span>
            )}
            {sc.status === "Counted" && canEdit && (
              <button className="btn-ghost" disabled={busy} onClick={() => move("Draft")} data-testid="sc-reopen"><Undo2 size={14} /> Back to counting</button>
            )}
            {["Draft", "Counted"].includes(sc.status) && canEdit && (
              <button className="btn-ghost" disabled={busy} onClick={() => { if (window.confirm("Cancel this count? Nothing will be corrected.")) move("Cancelled"); }}
                data-testid="sc-cancel"><Ban size={14} /> Cancel count</button>
            )}
          </div>
        </section>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[180px]">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--ink-3)]" aria-hidden="true" />
            <input value={q} onChange={(e) => setQ(e.target.value)} className={`${input} pl-9`} placeholder="Find an item"
              aria-label="Find an item" data-testid="sc-search" />
          </div>
          {draft && (
            <label className="text-sm flex items-center gap-2">
              <input type="checkbox" checked={onlyOpen} onChange={(e) => setOnlyOpen(e.target.checked)} data-testid="sc-only-open" />
              Not counted yet
            </label>
          )}
        </div>

        <ul className="space-y-2" data-testid="sc-lines">
          {lines.map((l) => (
            <li key={l.inventory_id} className="bg-white border border-[var(--border)] rounded-xl p-3 flex items-center gap-3"
              data-testid={`sc-line-${l.sku}`}>
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium truncate">{l.name}</div>
                <div className="text-xs text-[var(--ink-3)]"><span className="font-mono">{l.sku}</span>{l.location ? ` · ${l.location}` : ""}</div>
                {l.difference != null && (
                  <div className={`text-xs mt-0.5 ${l.difference < 0 ? "text-[var(--danger)]" : l.difference > 0 ? "text-[var(--moss)]" : "text-[var(--ink-3)]"}`}
                    data-testid={`sc-diff-${l.sku}`}>
                    CRM showed {l.system_qty} · {l.difference ? `${signed(l.difference)} ${l.unit || ""}` : "matches"}
                    {l.difference_value ? ` · ${money(l.difference_value)}` : ""}
                  </div>
                )}
                {l.note && <div className="text-xs text-amber-800">{l.note}</div>}
              </div>
              {draft && canEdit ? (
                <input type="number" inputMode="numeric" min="0" step="1" aria-label={`Counted ${l.name}`}
                  value={typed[l.inventory_id] ?? ""} placeholder="–"
                  onChange={(e) => setTyped((p) => ({ ...p, [l.inventory_id]: e.target.value }))}
                  onBlur={() => saveOne(l)} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
                  className="w-20 px-2 py-2 rounded-lg border border-[var(--border)] text-right text-base" data-testid={`sc-qty-${l.sku}`} />
              ) : (
                <div className="w-20 text-right text-base font-semibold">{l.counted_qty ?? "–"}</div>
              )}
            </li>
          ))}
          {!lines.length && <li className="text-sm text-[var(--ink-3)]">Nothing matches.</li>}
        </ul>
      </div>

      {approving && (
        <Dialog title={`Approve ${sc.count_no}?`} onClose={() => setApproving(false)} size="sm"
          footer={<><button className="btn-ghost" onClick={() => setApproving(false)}>Not yet</button>
            <button className="btn-primary" disabled={busy} data-testid="sc-approve-confirm"
              onClick={async () => { if (await move("Approved")) setApproving(false); }}>Approve and correct stock</button></>}>
          {diffs.length ? (
            <>
              <p className="text-sm mb-2">These go on the Stock Ledger as adjustments:</p>
              <ul className="text-sm space-y-1" data-testid="sc-approve-list">
                {diffs.map((l) => <li key={l.inventory_id}><span className="font-mono">{l.sku}</span> {l.name}: <b>{signed(l.difference)}</b></li>)}
              </ul>
            </>
          ) : <p className="text-sm">Everything counted matches the CRM. Nothing will change.</p>}
          {s.not_counted ? <p className="text-xs text-[var(--ink-3)] mt-2">{s.not_counted} item(s) weren't counted and stay as they are.</p> : null}
        </Dialog>
      )}
      {rejecting && <RejectDialog onClose={() => setRejecting(false)}
        onReject={async (reason) => { if (await move("Rejected", { reason })) setRejecting(false); }} />}
      {adding && <AddItemDialog onClose={() => setAdding(false)} onlyNew={new Set(sc.lines.map((l) => l.sku))}
        onAdd={async (item, qty) => { if (await saveLines([{ sku: item.sku, counted_qty: qty }], true)) setAdding(false); }} />}
    </>
  );
}

function RejectDialog({ onClose, onReject }) {
  const [reason, setReason] = useState("");
  return (
    <Dialog title="Reject this count" onClose={onClose} size="sm"
      footer={<><button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" disabled={!reason.trim()} onClick={() => onReject(reason.trim())} data-testid="sc-reject-confirm">Reject</button></>}>
      <label className={lbl} htmlFor="sc-reason">Why? The counter sees this.</label>
      <textarea id="sc-reason" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} className={input}
        placeholder="e.g. The back shelf wasn't counted" data-testid="sc-reason" />
    </Dialog>
  );
}

/** An item on the shelf that isn't on the sheet: search the stock list, then type how many. */
function AddItemDialog({ onClose, onAdd, onlyNew }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState([]);
  const [pick, setPick] = useState(null);
  const [qty, setQty] = useState("");
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return undefined; }
    const t = setTimeout(() => api.get("/inventory/lookup", { params: { q, source: "stock", limit: 15 } })
      .then(({ data }) => setHits((data || []).filter((i) => !i.virtual && !onlyNew.has(i.sku)))).catch(() => setHits([])), 250);
    return () => clearTimeout(t);
  }, [q, onlyNew]);
  return (
    <Dialog title="Add an item found" onClose={onClose} size="sm"
      footer={<><button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" disabled={!pick || qty === ""} onClick={() => onAdd(pick, qty)} data-testid="sc-add-save">Add</button></>}>
      <div className="space-y-3">
        <input value={q} onChange={(e) => { setQ(e.target.value); setPick(null); }} className={input} placeholder="Name or code"
          aria-label="Search the stock list" data-testid="sc-add-search" />
        <ul className="max-h-56 overflow-auto space-y-1">
          {hits.map((i) => (
            <li key={i.sku}>
              <button onClick={() => setPick(i)} data-testid={`sc-add-pick-${i.sku}`}
                className={`w-full text-left px-2 py-1.5 rounded-lg text-sm ${pick?.sku === i.sku ? "bg-[var(--brand-soft)]" : "hover:bg-[var(--surface-hover)]"}`}>
                <span className="font-mono text-xs">{i.sku}</span> {i.name}{i.location ? <span className="text-xs text-[var(--ink-3)]"> · {i.location}</span> : null}
              </button>
            </li>
          ))}
        </ul>
        {pick && (
          <div><label className={lbl} htmlFor="sc-add-qty">How many did you find?</label>
            <input id="sc-add-qty" type="number" inputMode="numeric" min="0" step="1" value={qty} onChange={(e) => setQty(e.target.value)}
              className={input} data-testid="sc-add-qty" /></div>
        )}
      </div>
    </Dialog>
  );
}

/** Admin: who approves stock counts unless a count names someone else (their task when a count is sent in). */
function CountApprover() {
  const [who, setWho] = useState(null);
  useEffect(() => { api.get("/stock-flow/settings").then(({ data }) => setWho(data.count_approver || "")).catch(() => setWho("")); }, []);
  if (who === null) return null;
  const save = async () => {
    try { setWho((await api.put("/stock-flow/settings", { count_approver: who })).data.count_approver || ""); toast.success("Saved"); }
    catch (e) { toast.error(errText(e, "Couldn't save")); }
  };
  return (
    <section className="rounded-xl border border-[var(--border)] bg-white p-3 sm:p-4" data-testid="sc-approver-setting">
      <h2 className="text-sm font-semibold flex items-center gap-2 mb-2"><Users size={15} /> Who approves stock counts</h2>
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-[220px] flex-1"><StaffPicker value={who} onChange={(v) => setWho(v || "")} testId="sc-approver-default" /></div>
        <button className="btn-primary" onClick={save} data-testid="sc-approver-save">Save</button>
      </div>
      <p className="text-xs text-[var(--ink-3)] mt-2">They get a task when a count is sent in. Anyone with the inventory “approve” right
        may approve, except the people who counted it.</p>
    </section>
  );
}
