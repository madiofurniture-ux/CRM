import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, Copy, FileDown, Lock, Trash2, Unlock, Images } from "lucide-react";
import api from "@/lib/api";
import { downloadPdf } from "@/lib/pdf";
import Topbar from "@/components/Topbar";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import NameOnlyCustomer from "@/components/NameOnlyCustomer";
import ProductImage from "@/components/studio/ProductImage";
import ProductDrawer from "@/components/studio/ProductDrawer";
import QuotationPanel from "@/components/studio/QuotationPanel";
import {
  ACTIVE_BOARD_KEY, errText, isConflict, money, requestId, variantText, writeLocal,
} from "@/components/studio/studioUtils";

/** /architect-studio/boards (list) and /architect-studio/boards/:id (builder). */
export default function Moodboards() {
  const { id } = useParams();
  return id ? <Builder id={id} /> : <BoardList />;
}

function BoardList() {
  const nav = useNavigate();
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const rid = useRef(requestId());

  const load = useCallback(() => {
    setErr(""); setRows(null);
    api.get("/moodboards", { skipCache: true }).then(({ data }) => setRows(data)).catch((e) => setErr(errText(e)));
  }, []);
  useEffect(load, [load]);

  const create = async (e) => {
    e.preventDefault();
    if (busy || !name.trim()) return;
    setBusy(true);
    try {
      const { data } = await api.post("/moodboards", { name: name.trim(), client_request_id: rid.current });
      nav(`/architect-studio/boards/${data.id}`);
    } catch (x) { toast.error(errText(x)); } finally { setBusy(false); }
  };

  return (
    <>
      <Topbar title="Moodboards" subtitle="Product selections for your projects" />
      <div className="p-4 sm:p-6 space-y-4 pb-24">
      <form onSubmit={create} className="flex gap-2 max-w-xl">
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} aria-label="New moodboard name" placeholder="New moodboard name"
               className="flex-1 min-h-[44px] px-3 rounded border border-[var(--color-border)] bg-[var(--color-surface)]" />
        <button type="submit" disabled={busy || !name.trim()}
                className="min-h-[44px] px-4 rounded bg-[var(--color-primary)] text-white text-sm font-semibold disabled:opacity-50">
          {busy ? "Creating…" : "Create"}
        </button>
      </form>
      {err && <ErrorState title="Couldn't load moodboards" hint={err} onRetry={load} />}
      {!err && !rows && <div className="h-32 rounded bg-black/5 animate-pulse" aria-busy="true" />}
      {rows && rows.length === 0 && <EmptyState icon={Images} title="No moodboards yet" hint="Name one above, or save a product from the Studio." />}
      {rows && rows.length > 0 && (
        <ul className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {rows.map((b) => (
            <li key={b.id}>
              <Link to={`/architect-studio/boards/${b.id}`}
                    className="block rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] overflow-hidden hover:border-[var(--color-primary)]">
                <div className="grid grid-cols-3 gap-px bg-[var(--color-border)]">
                  {[0, 1, 2].map((i) => <ProductImage key={i} src={b.items[i]?.product?.thumb} alt={b.items[i]?.product?.name} ratio="1 / 1" />)}
                </div>
                <div className="p-3">
                  <div className="font-semibold text-sm">{b.name}</div>
                  <div className="text-xs text-[var(--color-text-muted)]">
                    {b.item_count} {b.item_count === 1 ? "product" : "products"} · {b.status}
                    {b.customer_name ? ` · ${b.customer_name}` : ""}
                  </div>
                  {(b.quote_nos || []).length > 0 && (
                    <div className="text-xs mt-1 text-[var(--color-text-muted)]">Quotation {b.quote_nos.join(", ")}</div>
                  )}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
      </div>
    </>
  );
}

function Builder({ id }) {
  const nav = useNavigate();
  const [board, setBoard] = useState(null);
  const [config, setConfig] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [prices, setPrices] = useState(false);
  const [openSku, setOpenSku] = useState("");
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");

  const adopt = useCallback((b) => { setBoard(b); setName(b.name || ""); setNotes(b.notes || ""); }, []);
  const load = useCallback(() => {
    setErr("");
    api.get(`/moodboards/${id}`, { skipCache: true }).then(({ data }) => adopt(data)).catch((e) => setErr(errText(e, "Couldn't open this moodboard.")));
  }, [id, adopt]);
  useEffect(load, [load]);
  useEffect(() => { api.get("/studio/config", { skipCache: true }).then(({ data }) => setConfig(data)).catch(() => setConfig({})); }, []);
  useEffect(() => { if (board) writeLocal(ACTIVE_BOARD_KEY, { id: board.id, name: board.name }); }, [board?.id, board?.name]); // eslint-disable-line react-hooks/exhaustive-deps

  /** One write at a time; a stale save (409) reloads the board instead of overwriting it. */
  const run = async (fn, okMsg) => {
    if (busy) return null;
    setBusy(true);
    try {
      const { data } = await fn();
      if (data && data.items) adopt(data);
      if (okMsg) toast.success(okMsg);
      return data;
    } catch (e) {
      toast.error(errText(e));
      if (isConflict(e)) load();
      return null;
    } finally { setBusy(false); }
  };

  if (err) return <><Topbar title="Moodboard" /><div className="p-4 sm:p-6"><ErrorState title="Couldn't open this moodboard" hint={err} onRetry={load} /></div></>;
  if (!board) return <><Topbar title="Moodboard" /><div className="p-4 sm:p-6"><div className="h-48 rounded bg-black/5 animate-pulse" aria-busy="true" /></div></>;

  const rev = board.revision;
  const editable = board.editable && config?.can_edit;
  const put = (body, msg) => run(() => api.put(`/moodboards/${id}`, { ...body, expected_revision: rev }), msg);
  const move = (i, d) => {
    const order = board.items.map((x) => x.id);
    const j = i + d;
    if (j < 0 || j >= order.length) return;
    [order[i], order[j]] = [order[j], order[i]];
    run(() => api.put(`/moodboards/${id}/order`, { order, expected_revision: rev }));
  };
  const remove = (it) => run(() => api.delete(`/moodboards/${id}/items/${it.id}`, { params: { expected_revision: rev } }), "Removed");
  const saveItem = (it, body) => run(() => api.put(`/moodboards/${id}/items/${it.id}`, { ...body, expected_revision: rev }));
  const duplicate = async () => {
    const d = await run(() => api.post(`/moodboards/${id}/duplicate`, {}), "Copied");
    if (d?.id && d.id !== id) nav(`/architect-studio/boards/${d.id}`);
  };
  const del = async () => {
    if (!window.confirm(`Delete “${board.name}”? The products themselves are not affected.`)) return;
    const d = await run(() => api.delete(`/moodboards/${id}`), "Deleted");
    if (d) nav("/architect-studio/boards");
  };
  const pdf = async () => {
    setBusy(true);
    try { await downloadPdf(`/moodboards/${id}/pdf?prices=${prices ? "true" : "false"}`, board.name); }
    catch (e) { toast.error(errText(e, "Couldn't make the PDF.")); } finally { setBusy(false); }
  };

  return (
    <>
    <Topbar title={board.name || "Moodboard"} subtitle={`${board.status} · revision ${rev}`} />
    <div className="p-4 sm:p-6 space-y-4 pb-24">
      <div className="flex flex-wrap gap-2">
        <Link to="/architect-studio" className="min-h-[40px] px-3 inline-flex items-center rounded border border-[var(--color-border)] text-sm">Add products</Link>
        <button type="button" disabled={busy} onClick={pdf}
                className="min-h-[40px] px-3 inline-flex items-center gap-1 rounded bg-[var(--color-primary)] text-white text-sm font-semibold disabled:opacity-50">
          <FileDown size={14} /> PDF
        </button>
        {board.show_prices && (
          <label className="inline-flex items-center gap-1 text-xs min-h-[40px]">
            <input type="checkbox" checked={prices} onChange={(e) => setPrices(e.target.checked)} /> Include indicative prices
          </label>
        )}
        {config?.can_save && <button type="button" disabled={busy} onClick={duplicate} className="min-h-[40px] px-3 inline-flex items-center gap-1 rounded border border-[var(--color-border)] text-sm"><Copy size={14} /> Duplicate</button>}
        {config?.can_edit && (
          <button type="button" disabled={busy} onClick={() => put({ status: board.status === "Final" ? "Draft" : "Final" })}
                  className="min-h-[40px] px-3 inline-flex items-center gap-1 rounded border border-[var(--color-border)] text-sm">
            {board.status === "Final" ? <><Unlock size={14} /> Reopen</> : <><Lock size={14} /> Mark final</>}
          </button>
        )}
        <button type="button" disabled={busy} onClick={del} className="min-h-[40px] px-3 inline-flex items-center gap-1 rounded border border-[var(--color-border)] text-sm text-[var(--color-danger)] ml-auto"><Trash2 size={14} /> Delete</button>
      </div>

      <section className="grid md:grid-cols-2 gap-3">
        <div className="space-y-2">
          <label className="block text-xs text-[var(--color-text-muted)]">Name
            <input value={name} disabled={!editable} maxLength={120} onChange={(e) => setName(e.target.value)}
                   onBlur={() => name.trim() && name !== board.name && put({ name: name.trim() })}
                   className="mt-1 w-full min-h-[44px] px-3 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm text-[var(--color-text)]" />
          </label>
          <label className="block text-xs text-[var(--color-text-muted)]">Notes
            <textarea value={notes} disabled={!editable} rows={3} maxLength={600} onChange={(e) => setNotes(e.target.value)}
                      onBlur={() => notes !== (board.notes || "") && put({ notes })}
                      className="mt-1 w-full px-3 py-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm text-[var(--color-text)]" />
          </label>
        </div>
        <div>
          <div className="text-xs text-[var(--color-text-muted)] mb-1">Customer and project</div>
          {board.project_restricted && <div className="text-xs mb-1 text-[var(--color-text-muted)]">A project is linked; you don't have access to its details.</div>}
          <CustomerProjectPicker customerId={board.customer_id} projectId={board.project_id} disabled={!editable}
                                 onChange={({ customer, project }) => put({ customer_id: customer?.id || "", project_id: project?.id || "" }, "Link saved")} />
          {!board.customer_id && (
            <NameOnlyCustomer value={board.customer_name || ""} disabled={!editable} testid="board-name-only"
                              onSave={(n) => put({ customer_id: "", project_id: "", customer_name: n }, n ? "Customer name saved" : "Customer name removed")} />
          )}
        </div>
      </section>

      <QuotationPanel board={board} canCreate={Boolean(config?.can_save)} onBoard={adopt} onReload={load} />

      {board.items.length === 0 ? (
        <EmptyState icon={Images} title="This moodboard is empty" hint="Open the Studio and save products to it." />
      ) : (
        <ul className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3">
          {board.items.map((it, i) => (
            <Item key={`${it.id}-${rev}`} it={it} index={i} last={board.items.length - 1} editable={editable} busy={busy}
                  showPrice={board.show_prices} onMove={move} onRemove={remove} onSave={saveItem} onView={() => setOpenSku(it.sku)} />
          ))}
        </ul>
      )}
      {openSku && <ProductDrawer sku={openSku} config={{ ...config, can_edit: false }} onClose={() => setOpenSku("")} />}
    </div>
    </>
  );
}

function Item({ it, index, last, editable, busy, showPrice, onMove, onRemove, onSave, onView }) {
  const p = it.product;
  const [note, setNote] = useState(it.note || "");
  const [v, setV] = useState(it.variant || {});
  const dirty = note !== (it.note || "") || JSON.stringify(v) !== JSON.stringify(it.variant || {});
  return (
    <li className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] overflow-hidden flex flex-col">
      <button type="button" onClick={onView} aria-label={`View details of ${p.name}`}><ProductImage src={p.thumb} alt={p.name} /></button>
      <div className="p-3 space-y-1 flex-1">
        <div className="text-[11px] font-mono text-[var(--color-text-muted)]">{p.sku}</div>
        <div className="text-sm font-semibold">{p.name}</div>
        {!it.available && <div className="text-xs text-[var(--color-danger)]">Product no longer in the catalogue</div>}
        <div className="text-xs text-[var(--color-text-muted)]">{[p.division, p.category].filter(Boolean).join(" · ")}</div>
        {p.dimensions && <div className="text-xs text-[var(--color-text-muted)]">{p.dimensions}</div>}
        {showPrice && p.price != null && <div className="text-xs">{money(p.price)} indicative</div>}
        {p.needs_estimate && <div className="text-[11px] text-[var(--color-text-muted)]">Indicative; confirmed by the estimator</div>}
        {editable ? (
          <div className="grid grid-cols-2 gap-1 pt-1">
            {["finish", "colour", "material", "size"].map((k) => (
              <input key={k} aria-label={k} placeholder={k[0].toUpperCase() + k.slice(1)} maxLength={60} value={v[k] || ""}
                     onChange={(e) => setV({ ...v, [k]: e.target.value })}
                     className="min-h-[36px] px-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-xs" />
            ))}
            <textarea aria-label="Note" placeholder="Note" rows={2} maxLength={600} value={note} onChange={(e) => setNote(e.target.value)}
                      className="col-span-2 px-2 py-1 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-xs" />
            {dirty && (
              <button type="button" disabled={busy} onClick={() => onSave(it, { note, variant: v })}
                      className="col-span-2 min-h-[36px] rounded bg-[var(--color-primary)] text-white text-xs font-semibold disabled:opacity-50">Save changes</button>
            )}
          </div>
        ) : (
          <>
            {variantText(it.variant) && <div className="text-xs">{variantText(it.variant)}</div>}
            {it.note && <div className="text-xs text-[var(--color-text-muted)] whitespace-pre-line">{it.note}</div>}
          </>
        )}
      </div>
      {editable && (
        <div className="flex border-t border-[var(--color-border)]">
          <button type="button" disabled={busy || index === 0} onClick={() => onMove(index, -1)} aria-label="Move earlier" className="flex-1 min-h-[44px] flex items-center justify-center disabled:opacity-30"><ArrowUp size={16} /></button>
          <button type="button" disabled={busy || index === last} onClick={() => onMove(index, 1)} aria-label="Move later" className="flex-1 min-h-[44px] flex items-center justify-center disabled:opacity-30"><ArrowDown size={16} /></button>
          <button type="button" disabled={busy} onClick={() => onRemove(it)} aria-label={`Remove ${p.name}`} className="flex-1 min-h-[44px] flex items-center justify-center text-[var(--color-danger)]"><Trash2 size={16} /></button>
        </div>
      )}
    </li>
  );
}
