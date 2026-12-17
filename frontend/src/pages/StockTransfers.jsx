import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowLeft, ArrowRight, Plus, Truck, PackageCheck, Ban, Warehouse, Trash2, X } from "lucide-react";
import Topbar from "@/components/Topbar";
import Dialog from "@/components/ui/Dialog";
import EmptyState from "@/components/EmptyState";
import { Skeleton } from "@/components/ui/skeleton";
import api from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { newRequestId } from "@/lib/requestId";
import { useAuth } from "@/context/AuthContext";

/**
 * Stock sites and transfers (docs/STOCK_SITES.md). A company keeps stock at more than one site (MADIO: Kondapur
 * showroom, Bollaram godown). The main site holds whatever isn't recorded elsewhere, so nothing else changes for
 * sales and receipts. A transfer moves pieces between sites: Draft -> Dispatched (pieces leave the source and are
 * "on the way") -> Received (they arrive). Each step writes a pair of lines on the Stock Ledger; the company's
 * total never changes. GET/PUT /stock-sites, GET/POST /stock-transfers, PUT /stock-transfers/{id},
 * POST /stock-transfers/{id}/stage. Like Dynamics 365 transfer orders with an in-transit warehouse.
 */
const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm";
const TONE = {
  Draft: "bg-[var(--brand-soft)] text-[var(--brand-hover)]",
  Dispatched: "bg-[var(--warn-soft)] text-[var(--warn)]",
  Received: "bg-[var(--moss-soft)] text-[var(--moss)]",
  Cancelled: "bg-[var(--surface-2)] text-[var(--ink-2)]",
};
const STATUS_TEXT = { Draft: "Not sent yet", Dispatched: "On the way" };
const KINDS = [["showroom", "Showroom"], ["godown", "Godown"], ["site", "Project site"], ["other", "Other"]];

const errText = (e, fallback) => {
  const d = e?.response?.data?.detail;
  return typeof d === "string" ? d : d?.message || fallback;
};
const qtyText = (n) => (Number.isInteger(Number(n)) ? String(Number(n)) : Number(n).toFixed(2));

function Status({ status }) {
  return <span className={`inline-flex px-2 py-0.5 rounded-full text-[11px] font-medium ${TONE[status] || TONE.Draft}`}
    data-testid="tr-status">{STATUS_TEXT[status] || status}</span>;
}

export default function StockTransfers() {
  const { user, canDo } = useAuth();
  const [data, setData] = useState(null);
  const [show, setShow] = useState("open");
  const [openId, setOpenId] = useState(null);
  const [creating, setCreating] = useState(false);
  const [editingSites, setEditingSites] = useState(false);
  const canCreate = canDo("inventory", "create");
  const isAdmin = user?.role === "admin";

  const load = useCallback(() => api.get(`/stock-transfers?status=${show}`, { skipCache: true })
    .then(({ data: d }) => setData(d)).catch(() => { setData({ rows: [], sites: [] }); toast.error("Couldn't load transfers"); }), [show]);
  useEffect(() => { load(); }, [load]);

  if (openId) return <TransferSheet id={openId} onBack={() => { setOpenId(null); load(); }} />;

  const sites = data?.sites || [];
  const oneSite = sites.length < 2;
  return (
    <>
      <Topbar title="Stock Transfers" subtitle="Move stock between your showroom, godown and other sites" />
      <div className="p-4 md:p-6 space-y-4 max-w-5xl" data-testid="tr-page">
        <section className="rounded-xl border border-[var(--border)] bg-white p-3 sm:p-4" data-testid="tr-sites">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold flex items-center gap-2"><Warehouse size={15} /> Your sites</h2>
            {isAdmin && <button className="btn-ghost" onClick={() => setEditingSites(true)} data-testid="tr-sites-edit">Edit sites</button>}
          </div>
          <div className="flex flex-wrap gap-2 mt-2">
            {sites.map((s) => (
              <span key={s.id} className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-[var(--surface-2)] text-sm">
                {s.name}{s.default ? <span className="text-xs text-[var(--ink-3)]"> · main</span> : null}
              </span>
            ))}
          </div>
          <p className="text-xs text-[var(--ink-3)] mt-2">
            The main site holds every piece not recorded at another site, so sales and goods received work as before.
            {oneSite ? (isAdmin ? " Add your godown to start moving stock." : " Ask an admin to add your other sites.") : ""}
          </p>
        </section>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden" role="group" aria-label="Show">
            {[["open", "Open"], ["all", "All"]].map(([k, l]) => (
              <button key={k} onClick={() => setShow(k)} aria-pressed={show === k} data-testid={`tr-show-${k}`}
                className={`px-3 py-2 text-sm ${show === k ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>{l}</button>
            ))}
          </div>
          {canCreate && !oneSite && (
            <button className="btn-primary" onClick={() => setCreating(true)} data-testid="tr-new"><Plus size={15} /> New transfer</button>
          )}
        </div>

        {data === null ? (
          <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16 w-full" />)}</div>
        ) : data.rows.length === 0 ? (
          <EmptyState icon={Truck} title={show === "open" ? "No transfers on the way" : "No transfers yet"}
            hint="A transfer moves pieces from one site to another and keeps a record of who sent and received them." />
        ) : (
          <div className="space-y-2">
            {data.rows.map((t) => (
              <button key={t.id} onClick={() => setOpenId(t.id)} data-testid={`tr-row-${t.id}`}
                className="w-full text-left bg-white border border-[var(--border)] rounded-xl p-3 sm:p-4 hover:border-[var(--brand)]">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                      <span className="font-mono">{t.transfer_no}</span>
                      <span className="inline-flex items-center gap-1">{t.from_name} <ArrowRight size={13} /> {t.to_name}</span>
                    </div>
                    <div className="text-sm text-[var(--ink-2)]">
                      {(t.lines || []).length} item{(t.lines || []).length === 1 ? "" : "s"} · {qtyText(t.pieces)} pieces
                    </div>
                    <div className="text-xs text-[var(--ink-3)]">{fmtDate(t.date)}{t.note ? ` · ${t.note}` : ""}</div>
                  </div>
                  <Status status={t.status} />
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
      {creating && <TransferDialog sites={sites} onClose={() => setCreating(false)}
        onSaved={(t) => { setCreating(false); setOpenId(t.id); }} />}
      {editingSites && <SitesDialog sites={sites} onClose={() => setEditingSites(false)}
        onSaved={() => { setEditingSites(false); load(); }} />}
    </>
  );
}

/** New transfer, or a draft's changes: from / to, the items with how many, a note. */
function TransferDialog({ sites, draft, onClose, onSaved }) {
  const main = sites.find((s) => s.default) || sites[0] || {};
  const other = sites.find((s) => s.id !== main.id) || {};
  const [f, setF] = useState({
    from_site: draft?.from_site || main.id || "", to_site: draft?.to_site || other.id || "", note: draft?.note || "",
  });
  const [lines, setLines] = useState(() => (draft?.lines || []).map((l) => ({ sku: l.sku, name: l.name, unit: l.unit, qty: String(l.qty) })));
  const [q, setQ] = useState("");
  const [hits, setHits] = useState([]);
  const [requestId] = useState(newRequestId);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return undefined; }
    const t = setTimeout(() => api.get(`/inventory/lookup?source=stock&limit=15&q=${encodeURIComponent(q.trim())}`, { skipCache: true })
      .then(({ data }) => setHits((data || []).filter((i) => !i.virtual && !i.set))).catch(() => setHits([])), 250);
    return () => clearTimeout(t);
  }, [q]);
  const add = (i) => {
    setLines((p) => (p.some((l) => l.sku === i.sku) ? p : [...p, { sku: i.sku, name: i.name, unit: i.unit || "pcs", qty: "1" }]));
    setQ(""); setHits([]);
  };
  const setQty = (sku, v) => setLines((p) => p.map((l) => (l.sku === sku ? { ...l, qty: v } : l)));
  const save = async () => {
    setBusy(true);
    const body = { ...f, lines: lines.map((l) => ({ sku: l.sku, qty: l.qty })) };
    try {
      const { data } = draft
        ? await api.put(`/stock-transfers/${draft.id}`, body)
        : await api.post("/stock-transfers", { ...body, request_id: requestId });
      onSaved(data);
    } catch (e) { toast.error(errText(e, "Couldn't save the transfer")); } finally { setBusy(false); }
  };
  const ready = f.from_site && f.to_site && f.from_site !== f.to_site && lines.length > 0 && lines.every((l) => Number(l.qty) > 0);
  return (
    <Dialog title={draft ? `Change ${draft.transfer_no}` : "New transfer"} onClose={onClose} size="md"
      footer={<><button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" onClick={save} disabled={busy || !ready} data-testid="tr-save">Save</button></>}>
      <div className="space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div><label className={lbl} htmlFor="tr-from">From</label>
            <select id="tr-from" value={f.from_site} onChange={(e) => setF((p) => ({ ...p, from_site: e.target.value }))}
              className={input} data-testid="tr-from">
              {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select></div>
          <div><label className={lbl} htmlFor="tr-to">To</label>
            <select id="tr-to" value={f.to_site} onChange={(e) => setF((p) => ({ ...p, to_site: e.target.value }))}
              className={input} data-testid="tr-to">
              {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select></div>
        </div>
        {f.from_site && f.from_site === f.to_site && <p className="text-xs text-[var(--danger)]">Pick two different sites.</p>}
        <div>
          <label className={lbl} htmlFor="tr-search">Add items</label>
          <input id="tr-search" value={q} onChange={(e) => setQ(e.target.value)} className={input} placeholder="Name or code"
            data-testid="tr-search" />
          {hits.length > 0 && (
            <ul className="mt-1 max-h-48 overflow-auto border border-[var(--border)] rounded-lg divide-y divide-[var(--border)]">
              {hits.map((i) => (
                <li key={i.sku}>
                  <button onClick={() => add(i)} data-testid={`tr-pick-${i.sku}`}
                    className="w-full text-left px-2 py-1.5 text-sm hover:bg-[var(--surface-hover)]">
                    <span className="font-mono text-xs">{i.sku}</span> {i.name}
                    <span className="text-xs text-[var(--ink-3)]"> · {qtyText(i.on_hand ?? 0)} in stock</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        {lines.length > 0 && (
          <ul className="space-y-1" data-testid="tr-lines">
            {lines.map((l) => (
              <li key={l.sku} className="flex items-center gap-2 text-sm">
                <span className="flex-1 min-w-0 truncate"><span className="font-mono text-xs">{l.sku}</span> {l.name}</span>
                <input type="number" inputMode="decimal" min="0" step="1" value={l.qty} onChange={(e) => setQty(l.sku, e.target.value)}
                  aria-label={`How many ${l.name}`} className="w-20 px-2 py-1 rounded-lg border border-[var(--border)] text-right"
                  data-testid={`tr-qty-${l.sku}`} />
                <span className="text-xs text-[var(--ink-3)] w-8">{l.unit}</span>
                <button onClick={() => setLines((p) => p.filter((x) => x.sku !== l.sku))} aria-label={`Take ${l.name} off`}
                  className="btn-ghost p-1"><X size={14} /></button>
              </li>
            ))}
          </ul>
        )}
        <div><label className={lbl} htmlFor="tr-note">Note (optional)</label>
          <input id="tr-note" value={f.note} onChange={(e) => setF((p) => ({ ...p, note: e.target.value }))} className={input}
            placeholder="e.g. Vehicle, who is carrying it" /></div>
      </div>
    </Dialog>
  );
}

/** One transfer: its lines, and the next step (send, receive, cancel). */
function TransferSheet({ id, onBack }) {
  const { canDo } = useAuth();
  const [t, setT] = useState(null);
  const [sites, setSites] = useState([]);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => Promise.all([
    api.get(`/stock-transfers/${id}`, { skipCache: true }),
    api.get("/stock-sites", { skipCache: true }),
  ]).then(([a, b]) => { setT(a.data); setSites(b.data.sites || []); })
    .catch((e) => { toast.error(errText(e, "Couldn't open the transfer")); onBack(); }), [id, onBack]);
  useEffect(() => { load(); }, [load]);
  if (!t) return <div className="p-6"><Skeleton className="h-40 w-full" /></div>;

  const canEdit = canDo("inventory", "edit");
  const short = t.status === "Draft" && (t.lines || []).some((l) => l.at_source != null && Number(l.at_source) < Number(l.qty));
  const move = async (stage) => {
    setBusy(true);
    try {
      setT((await api.post(`/stock-transfers/${id}/stage`, { stage })).data);
      toast.success({ Dispatched: "Sent: the pieces are on the way", Received: "Received: stock is at the new site",
        Cancelled: "Transfer cancelled" }[stage]);
    } catch (e) { toast.error(errText(e, "Couldn't do that")); load(); } finally { setBusy(false); }
  };
  return (
    <>
      <Topbar title={`Transfer ${t.transfer_no}`} subtitle={`${t.from_name} to ${t.to_name}`} />
      <div className="p-4 md:p-6 space-y-4 max-w-3xl" data-testid="tr-sheet">
        <button className="btn-ghost" onClick={onBack} data-testid="tr-back"><ArrowLeft size={15} /> All transfers</button>
        <section className="bg-white border border-[var(--border)] rounded-xl p-3 sm:p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold">
              {t.from_name} <ArrowRight size={14} /> {t.to_name}
            </div>
            <Status status={t.status} />
          </div>
          <div className="text-xs text-[var(--ink-3)]">
            {fmtDate(t.date)}
            {t.dispatched_by ? ` · Sent by ${t.dispatched_by}` : ""}
            {t.received_by ? ` · Received by ${t.received_by}` : ""}
            {t.note ? ` · ${t.note}` : ""}
          </div>
          <table className="w-full text-sm" data-no-stack>
            <thead><tr className="text-left text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
              <th className="py-1">Item</th><th className="py-1 text-right">Moving</th>
              {t.status === "Draft" && <th className="py-1 text-right">At {t.from_name}</th>}
            </tr></thead>
            <tbody>
              {(t.lines || []).map((l) => {
                const low = l.at_source != null && Number(l.at_source) < Number(l.qty);
                return (
                  <tr key={l.inventory_id} className="border-t border-[var(--border)]" data-testid={`tr-line-${l.sku}`}>
                    <td className="py-1.5"><span className="font-mono text-xs">{l.sku}</span> {l.name}</td>
                    <td className="py-1.5 text-right">{qtyText(l.qty)} {l.unit}</td>
                    {t.status === "Draft" && (
                      <td className={`py-1.5 text-right ${low ? "text-[var(--danger)] font-medium" : ""}`}>{qtyText(l.at_source ?? 0)}</td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
          {short && <p className="text-sm text-[var(--danger)]" data-testid="tr-short">
            {t.from_name} has fewer pieces than this transfer asks for. Change the numbers, or move them there first.</p>}
        </section>
        {canEdit && t.status === "Draft" && (
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" disabled={busy || short} onClick={() => move("Dispatched")} data-testid="tr-dispatch">
              <Truck size={15} /> Send now</button>
            <button className="btn-ghost" onClick={() => setEditing(true)} data-testid="tr-edit">Change</button>
            <button className="btn-ghost text-[var(--danger)]" disabled={busy} onClick={() => move("Cancelled")} data-testid="tr-cancel">
              <Ban size={15} /> Cancel transfer</button>
          </div>
        )}
        {canEdit && t.status === "Dispatched" && (
          <button className="btn-primary" disabled={busy} onClick={() => move("Received")} data-testid="tr-receive">
            <PackageCheck size={15} /> Mark received at {t.to_name}</button>
        )}
      </div>
      {editing && <TransferDialog sites={sites} draft={t} onClose={() => setEditing(false)}
        onSaved={() => { setEditing(false); load(); }} />}
    </>
  );
}

/** Admin: the company's stock sites. One is the main site; ids stay when a site is renamed. */
function SitesDialog({ sites, onClose, onSaved }) {
  const [rows, setRows] = useState(() => sites.map((s) => ({ ...s })));
  const [busy, setBusy] = useState(false);
  const set = (i, k, v) => setRows((p) => p.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const makeMain = (i) => setRows((p) => p.map((r, j) => ({ ...r, default: j === i })));
  const save = async () => {
    setBusy(true);
    try { await api.put("/stock-sites", { sites: rows }); toast.success("Sites saved"); onSaved(); }
    catch (e) { toast.error(errText(e, "Couldn't save the sites")); } finally { setBusy(false); }
  };
  return (
    <Dialog title="Stock sites" onClose={onClose} size="md"
      footer={<><button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" onClick={save} disabled={busy || rows.some((r) => !String(r.name || "").trim())}
          data-testid="tr-sites-save">Save</button></>}>
      <div className="space-y-3">
        {rows.map((r, i) => (
          <div key={r.id || `new-${i}`} className="rounded-lg border border-[var(--border)] p-2 space-y-2" data-testid={`tr-site-${i}`}>
            <div className="flex gap-2">
              <input value={r.name || ""} onChange={(e) => set(i, "name", e.target.value)} className={input}
                aria-label="Site name" placeholder="e.g. Bollaram Godown" data-testid={`tr-site-name-${i}`} />
              <select value={r.kind || "other"} onChange={(e) => set(i, "kind", e.target.value)} className={`${input} w-36`}
                aria-label="Kind of site">
                {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </div>
            <input value={r.address || ""} onChange={(e) => set(i, "address", e.target.value)} className={input}
              aria-label="Address" placeholder="Address (optional)" />
            <div className="flex items-center justify-between">
              <label className="inline-flex items-center gap-2 text-sm">
                <input type="radio" name="tr-main" checked={!!r.default} onChange={() => makeMain(i)} data-testid={`tr-site-main-${i}`} />
                Main site (holds stock not recorded elsewhere)
              </label>
              {!r.default && (
                <button className="btn-ghost p-1 text-[var(--danger)]" onClick={() => setRows((p) => p.filter((_, j) => j !== i))}
                  aria-label={`Remove ${r.name || "site"}`}><Trash2 size={14} /></button>
              )}
            </div>
          </div>
        ))}
        <button className="btn-ghost" onClick={() => setRows((p) => [...p, { name: "", kind: "godown", address: "", default: false }])}
          data-testid="tr-site-add"><Plus size={15} /> Add a site</button>
        <p className="text-xs text-[var(--ink-3)]">A site that still holds stock, or is on an open transfer, can't be removed.
          The main site can't change while stock is recorded at other sites.</p>
      </div>
    </Dialog>
  );
}
