import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { PackageCheck, Truck, CheckCircle2, ClipboardCheck, Pencil, Users } from "lucide-react";
import Topbar from "@/components/Topbar";
import Dialog from "@/components/ui/Dialog";
import EmptyState from "@/components/EmptyState";
import StageBadge from "@/components/StageBadge";
import StaffPicker from "@/components/StaffPicker";
import { Skeleton } from "@/components/ui/skeleton";
import ReceiveGoodsDialog from "@/components/purchasing/ReceiveGoodsDialog";
import api from "@/lib/api";
import { fmtDate, todayIST } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";

/**
 * Goods Receipts (docs/STOCK_FLOW.md): what the store is waiting for. One per issued purchase order, moved through
 * Expected -> Arrived -> Checked -> Received (Receive goods puts it into stock). Each step gives the store person a task
 * on their day. GET /goods-receipts, POST /goods-receipts/{id}/stage, PUT /goods-receipts/{id}.
 */
const STEPS = ["Expected", "Arrived", "Checked", "Received"];
const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm";

export default function GoodsReceipts() {
  const { user } = useAuth();
  const [rows, setRows] = useState(null);
  const [show, setShow] = useState("open");
  const [receiving, setReceiving] = useState(null);   // a goods receipt
  const [checking, setChecking] = useState(null);
  const [editing, setEditing] = useState(null);
  const today = todayIST();

  const load = useCallback(() => api.get("/goods-receipts", { params: { status: show }, skipCache: true })
    .then(({ data }) => setRows(data)).catch(() => { setRows([]); toast.error("Couldn't load goods receipts"); }), [show]);
  useEffect(() => { load(); }, [load]);

  const move = async (g, stage, note) => {
    try {
      await api.post(`/goods-receipts/${g.id}/stage`, { stage, note });
      toast.success(`${g.po_no}: ${stage.toLowerCase()}`);
      load();
      return true;
    } catch (e) {
      const d = e?.response?.data?.detail;
      toast.error(typeof d === "string" ? d : d?.message || "Couldn't save that step");
      return false;
    }
  };

  return (
    <>
      <Topbar title="Goods Receipts" subtitle="What the store is waiting for, step by step" />
      <div className="p-4 md:p-6 space-y-4 max-w-5xl" data-testid="grn-page">
        <p className="text-sm text-[var(--ink-2)]">
          Every issued purchase order is expected here. Tap <b>Goods arrived</b> when the truck comes, <b>Checked</b> after
          counting and looking for damage, then <b>Receive goods</b> to put them into stock. Each step puts a task on the
          store person's day; it ticks itself off when the next step is done.
        </p>
        {user?.role === "admin" && <StockPeople />}
        <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden" role="group" aria-label="Show">
          {[["open", "Waiting"], ["all", "All"]].map(([k, l]) => (
            <button key={k} onClick={() => setShow(k)} aria-pressed={show === k} data-testid={`grn-show-${k}`}
              className={`px-3 py-2 text-sm ${show === k ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>{l}</button>
          ))}
        </div>

        {rows === null ? (
          <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-20 w-full" />)}</div>
        ) : rows.length === 0 ? (
          <EmptyState icon={PackageCheck} title={show === "open" ? "Nothing is expected right now" : "No goods receipts yet"}
            hint="When a purchase order is issued, it shows up here for the store." />
        ) : (
          <div className="space-y-2">
            {rows.map((g) => {
              const late = ["Expected", "Arrived", "Checked"].includes(g.status) && g.expected_date && g.expected_date < today;
              const p = g.progress || {};
              return (
                <div key={g.id} className="bg-white border border-[var(--border)] rounded-xl p-3 sm:p-4" data-testid={`grn-${g.id}`}>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                        <span className="font-mono">{g.grn_no}</span>
                        <Link to="/purchase-orders" className="font-normal text-xs text-[var(--brand)] hover:underline">{g.po_no}</Link>
                        {g.division && <span className="text-xs font-normal text-[var(--ink-3)]">{g.division}</span>}
                      </div>
                      <div className="text-sm">{g.items}{p.ordered ? ` · ${p.received || 0} of ${p.ordered} received` : ""}</div>
                      <div className={`text-xs mt-0.5 ${late ? "text-[var(--danger)] font-semibold" : "text-[var(--ink-3)]"}`}>
                        {g.expected_date ? `Expected ${fmtDate(g.expected_date)}${late ? " · late" : ""}` : "No expected date"}
                        <span className="text-[var(--ink-3)] font-normal"> · {g.assigned_to ? `Store: ${g.assigned_to}` : "Nobody named"}</span>
                      </div>
                      {g.check_note && <div className="text-xs text-amber-800 mt-0.5">Check: {g.check_note}</div>}
                    </div>
                    <StageBadge stage={g.status} />
                  </div>
                  <ol className="flex flex-wrap gap-1 mt-2 text-[11px]" aria-label="Steps">
                    {STEPS.map((s, i) => {
                      const at = STEPS.indexOf(g.status);
                      return <li key={s} className={`px-2 py-0.5 rounded-full ${i <= at ? "bg-teal-100 text-teal-800" : "bg-[var(--surface-2,#F1F5F9)] text-[var(--ink-3)]"}`}>{i + 1}. {s}</li>;
                    })}
                  </ol>
                  {!["Received", "Cancelled"].includes(g.status) && (
                    <div className="flex flex-wrap gap-2 mt-3">
                      {g.status === "Expected" && (
                        <button className="btn-secondary" onClick={() => move(g, "Arrived")} data-testid={`grn-arrived-${g.id}`}>
                          <Truck size={15} /> Goods arrived
                        </button>
                      )}
                      {["Expected", "Arrived"].includes(g.status) && (
                        <button className="btn-secondary" onClick={() => setChecking(g)} data-testid={`grn-checked-${g.id}`}>
                          <ClipboardCheck size={15} /> Checked
                        </button>
                      )}
                      <button className="btn-primary" onClick={() => setReceiving(g)} data-testid={`grn-receive-${g.id}`}>
                        <PackageCheck size={15} /> Receive goods
                      </button>
                      <button className="btn-ghost" onClick={() => setEditing(g)} data-testid={`grn-edit-${g.id}`}>
                        <Pencil size={14} /> Change
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {receiving && (
        <ReceiveGoodsDialog poId={receiving.purchase_order_id} onClose={() => setReceiving(null)}
          onDone={() => { setReceiving(null); load(); }} />
      )}
      {checking && <CheckDialog g={checking} onClose={() => setChecking(null)}
        onSave={async (note) => { if (await move(checking, "Checked", note)) setChecking(null); }} />}
      {editing && <EditDialog g={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />}
    </>
  );
}

function CheckDialog({ g, onClose, onSave }) {
  const [note, setNote] = useState("");
  return (
    <Dialog title={`Checked ${g.po_no}`} onClose={onClose} size="sm"
      footer={<><button className="btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn-primary" onClick={() => onSave(note)} data-testid="grn-check-save"><CheckCircle2 size={15} /> All checked</button></>}>
      <label className={lbl} htmlFor="grn-note">Anything wrong? (optional)</label>
      <textarea id="grn-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} className={input}
        placeholder="e.g. 1 pouf scratched, 2 chairs short" data-testid="grn-check-note" />
    </Dialog>
  );
}

function EditDialog({ g, onClose, onSaved }) {
  const [f, setF] = useState({ assigned_to: g.assigned_to || "", expected_date: g.expected_date || "", notes: g.notes || "" });
  const save = async () => {
    try { await api.put(`/goods-receipts/${g.id}`, f); toast.success("Saved"); onSaved(); }
    catch (e) { toast.error(e?.response?.data?.detail || "Couldn't save"); }
  };
  return (
    <Dialog title={`${g.grn_no} · ${g.po_no}`} onClose={onClose} size="sm"
      footer={<><button className="btn-secondary" onClick={onClose}>Cancel</button><button className="btn-primary" onClick={save} data-testid="grn-edit-save">Save</button></>}>
      <div className="space-y-3">
        <div><span className={lbl}>Who receives it</span>
          <StaffPicker value={f.assigned_to} onChange={(v) => setF((p) => ({ ...p, assigned_to: v || "" }))} testId="grn-edit-person" /></div>
        <div><label className={lbl} htmlFor="grn-date">Expected on</label>
          <input id="grn-date" type="date" value={f.expected_date} onChange={(e) => setF((p) => ({ ...p, expected_date: e.target.value }))} className={input} /></div>
        <div><label className={lbl} htmlFor="grn-notes">Notes</label>
          <input id="grn-notes" value={f.notes} onChange={(e) => setF((p) => ({ ...p, notes: e.target.value }))} className={input} /></div>
      </div>
    </Dialog>
  );
}

/** Admin: who receives goods and who takes deliveries out, unless a record names someone else. */
function StockPeople() {
  const [f, setF] = useState(null);
  useEffect(() => { api.get("/stock-flow/settings").then(({ data }) => setF(data)).catch(() => setF({ receiver: "", delivery_person: "" })); }, []);
  if (!f) return null;
  const save = async () => {
    try { setF((await api.put("/stock-flow/settings", f)).data); toast.success("Saved"); }
    catch (e) { toast.error(e?.response?.data?.detail || "Couldn't save"); }
  };
  return (
    <section className="rounded-xl border border-[var(--border)] bg-white p-3 sm:p-4" data-testid="stock-people">
      <h2 className="text-sm font-semibold flex items-center gap-2 mb-2"><Users size={15} /> Who handles stock</h2>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div><span className={lbl}>Receives goods at the store</span>
          <StaffPicker value={f.receiver} onChange={(v) => setF((p) => ({ ...p, receiver: v || "" }))} testId="stock-receiver" /></div>
        <div><span className={lbl}>Takes deliveries to customers</span>
          <StaffPicker value={f.delivery_person} onChange={(v) => setF((p) => ({ ...p, delivery_person: v || "" }))} testId="stock-delivery" /></div>
      </div>
      <div className="flex items-center gap-3 mt-3">
        <button className="btn-primary" onClick={save} data-testid="stock-people-save">Save</button>
        <span className="text-xs text-[var(--ink-3)]">The steps and their tasks are set in Admin → <Link className="underline" to="/admin/workflows">Workflows</Link> (Goods Receipts, Delivery Challans).</span>
      </div>
    </section>
  );
}
