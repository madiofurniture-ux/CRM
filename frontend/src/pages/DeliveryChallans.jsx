import { useCallback, useEffect, useMemo, useState } from "react";
import { DivisionLogo } from "@/components/BrandLogo";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Ban, Camera, CheckCircle2, Download, FileText, MessageCircle, Pencil, Plus, ReceiptText, Search, Truck, X } from "lucide-react";
import EWayBillDialog, { EwayChip } from "@/components/EWayBillDialog";
import Topbar from "@/components/Topbar";
import StageBadge from "@/components/StageBadge";
import api, { API } from "@/lib/api";
import { downloadFile, downloadPdf } from "@/lib/pdf";
import { fmtDate, todayIST } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { waHref } from "@/components/products/productText";
import StaffPicker from "@/components/StaffPicker";
import { matchesSearch } from "@/lib/phone";

// Draft → Dispatched (staff confirm: vehicle / driver) → Delivered (customer confirms receipt).
// Quantities only, no prices; stock is moved by the tax invoice, not here. docs/DELIVERY_CHALLANS.md
const TABS = ["Open", "Draft", "Dispatched", "Delivered", "Cancelled", "All"];
const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]";
const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";

export const publicChallanUrl = (token) =>
  `${API.startsWith("http") ? API : `${window.location.origin}${API}`}/public/delivery-challans/${token}`;

const qtyText = (q) => Number(q || 0).toLocaleString("en-IN", { maximumFractionDigits: 3 });
const totalQty = (dc) => (dc.lines || []).reduce((a, l) => a + Number(l.qty || 0), 0);

function waText(dc) {
  const items = (dc.lines || []).slice(0, 6).map((l) => `• ${l.description} × ${qtyText(l.qty)}`).join("\n");
  const more = (dc.lines || []).length > 6 ? `\n…and ${(dc.lines || []).length - 6} more` : "";
  const how = [dc.vehicle_no && `Vehicle ${dc.vehicle_no}`, dc.driver_name && `Driver ${dc.driver_name}${dc.driver_phone ? ` (${dc.driver_phone})` : ""}`]
    .filter(Boolean).join(", ");
  return `Dear ${dc.customer || "Sir/Madam"}, your order ${dc.sale_no || ""} has been dispatched.\n`
    + `Delivery challan ${dc.dc_no}${how ? ` · ${how}` : ""}\n${items}${more}\n\n`
    + `Challan: ${publicChallanUrl(dc.share_token)}\nPlease check the items and sign the challan on delivery.`;
}

export default function DeliveryChallans() {
  const { canAccess } = useAuth();
  const canWrite = canAccess("sales");
  const [rows, setRows] = useState([]);
  const [tab, setTab] = useState("Open");
  const [q, setQ] = useState("");
  const [params, setParams] = useSearchParams();
  const [creating, setCreating] = useState(null);       // sale id a new challan is for ("" = pick an order)
  const [editing, setEditing] = useState(null);
  const [dispatching, setDispatching] = useState(null);
  const [delivering, setDelivering] = useState(null);
  const [justSent, setJustSent] = useState(null);       // a challan just dispatched: offer WhatsApp
  const [ewayFor, setEwayFor] = useState(null);         // challan whose e-way bill is open
  const [eways, setEways] = useState({});               // challan id -> saved e-way bill (status, number, expiry)

  const load = useCallback(() => {
    api.get("/eway-bills", { params: { kind: "challan" }, skipCache: true })
      .then(({ data }) => setEways(Object.fromEntries((data || []).filter((e) => e.challan_id).map((e) => [e.challan_id, e])))).catch(() => {});
    return api.get("/delivery-challans", { skipCache: true }).then(({ data }) => setRows(data)).catch(() => setRows([]));
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {                                     // /delivery-challans?sale=<id> (Sales Register button)
    const sale = params.get("sale");
    if (sale === null) return;
    setCreating(sale);
    params.delete("sale");
    setParams(params, { replace: true });
  }, [params, setParams]);

  const shown = useMemo(() => {
    const s = q.trim().toLowerCase();
    return rows.filter((r) => (tab === "All" || (tab === "Open" ? ["Draft", "Dispatched"].includes(r.status) : r.status === tab))
      && matchesSearch(s, [r.dc_no, r.sale_no, r.customer, r.vehicle_no, r.phone], [r.phone]));
  }, [rows, tab, q]);
  const count = (t) => rows.filter((r) => (t === "All" ? true : t === "Open" ? ["Draft", "Dispatched"].includes(r.status) : r.status === t)).length;

  const cancel = async (dc) => {
    const reason = window.prompt(`Cancel ${dc.dc_no}? Its quantities go back to the order. Reason:`);
    if (reason === null) return;
    try { await api.post(`/delivery-challans/${dc.id}/cancel`, { reason }); toast.success(`${dc.dc_no} cancelled`); load(); }
    catch (e) { toast.error(e?.response?.data?.detail || "Couldn't cancel"); }
  };
  const after = (dc, msg) => { toast.success(msg); load(); if (dc?.status === "Dispatched") setJustSent(dc); };

  return (
    <>
      <Topbar title="Delivery Challans" subtitle={`${count("Draft")} draft · ${count("Dispatched")} on the way · ${count("Delivered")} delivered`}
              onAdd={canWrite ? () => setCreating("") : undefined} addLabel="New Challan" />
      <div className="p-3 sm:p-6 space-y-3" data-testid="dc-page">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1 bg-[var(--surface-2)] rounded-lg p-0.5 overflow-x-auto max-w-full">
            {TABS.map((t) => (
              <button key={t} type="button" onClick={() => setTab(t)} data-testid={`dc-tab-${t}`}
                      className={`px-3 py-1.5 text-sm rounded-md font-medium whitespace-nowrap ${tab === t ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}>
                {t} <span className="ml-1 text-[10px] font-mono text-[var(--ink-3)]">{count(t)}</span>
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 px-3 py-2 rounded-lg border border-[var(--border)] bg-white w-full sm:w-72">
            <Search size={14} className="text-[var(--ink-3)]" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Challan, order, customer, vehicle…" className="flex-1 outline-none text-sm min-w-0" data-testid="dc-search" />
          </div>
        </div>

        <div className="space-y-2">
          {shown.map((dc) => (
            <div key={dc.id} className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-3 sm:p-4" data-testid={`dc-${dc.id}`}>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 font-mono text-sm font-semibold">{dc.dc_no} <span className="font-sans font-normal text-xs text-[var(--ink-3)]">{fmtDate(dc.date)}</span>
                    <DivisionLogo division={dc.division} className="h-4" /></div>
                  <div className="text-sm font-medium truncate">
                    {dc.customer_id ? <Link to={`/customers/${dc.customer_id}`} className="hover:underline">{dc.customer}</Link> : dc.customer}
                    <span className="ml-2 text-xs font-normal text-[var(--ink-3)]">Order {dc.sale_no}</span>
                  </div>
                  <div className="text-xs text-[var(--ink-3)] mt-0.5">
                    {(dc.lines || []).length} item{(dc.lines || []).length === 1 ? "" : "s"} · {qtyText(totalQty(dc))} qty
                    {dc.vehicle_no && ` · ${dc.vehicle_no}`}{dc.driver_name && ` · ${dc.driver_name}`}
                    {dc.delivery_by && ` · by ${dc.delivery_by}`}
                  </div>
                  {dc.status === "Delivered" && (
                    <div className="text-xs text-[var(--moss)] mt-0.5">Received by {dc.received_by} on {fmtDate(dc.delivered_date)}{dc.receipt_remarks ? ` · ${dc.receipt_remarks}` : ""}</div>
                  )}
                  {dc.status === "Cancelled" && dc.cancel_reason && <div className="text-xs text-[var(--ink-3)] mt-0.5">Cancelled: {dc.cancel_reason}</div>}
                  {eways[dc.id] && <div className="mt-1"><EwayChip row={eways[dc.id]} /></div>}
                </div>
                <StageBadge stage={dc.status} />
              </div>
              <div className="flex flex-wrap gap-1.5 mt-2.5">
                <button type="button" className="dc-btn" onClick={() => downloadPdf(`/delivery-challans/${dc.id}/pdf`, dc.dc_no).catch(() => toast.error("Couldn't get the PDF"))}
                        data-testid={`dc-pdf-${dc.id}`}><FileText size={14} /> PDF</button>
                {canWrite && dc.status === "Draft" && <>
                  <button type="button" className="dc-btn dc-primary" onClick={() => setDispatching(dc)} data-testid={`dc-dispatch-${dc.id}`}><Truck size={14} /> Confirm dispatch</button>
                  <button type="button" className="dc-btn" onClick={() => setEditing(dc)} data-testid={`dc-edit-${dc.id}`}><Pencil size={14} /> Edit</button>
                </>}
                {canWrite && dc.status === "Dispatched" && (
                  <button type="button" className="dc-btn dc-primary" onClick={() => setDelivering(dc)} data-testid={`dc-deliver-${dc.id}`}><CheckCircle2 size={14} /> Confirm receipt</button>
                )}
                {["Dispatched", "Delivered"].includes(dc.status) && dc.share_token && dc.phone && (
                  <a className="dc-btn" href={waHref(dc.phone, waText(dc))} target="_blank" rel="noreferrer" data-testid={`dc-wa-${dc.id}`}><MessageCircle size={14} /> WhatsApp</a>
                )}
                {(eways[dc.id] || (canWrite && ["Draft", "Dispatched"].includes(dc.status))) && (
                  <button type="button" className="dc-btn" onClick={() => setEwayFor(dc)} data-testid={`dc-eway-${dc.id}`}><ReceiptText size={14} /> E-way bill</button>
                )}
                {dc.has_proof && (
                  <button type="button" className="dc-btn" onClick={() => downloadFile(`/delivery-challans/${dc.id}/proof`, `${dc.dc_no} signed`).catch(() => toast.error("Couldn't get the proof"))}>
                    <Download size={14} /> Signed copy</button>
                )}
                {canWrite && ["Draft", "Dispatched"].includes(dc.status) && (
                  <button type="button" className="dc-btn text-[var(--danger)]" onClick={() => cancel(dc)} data-testid={`dc-cancel-${dc.id}`}><Ban size={14} /> Cancel</button>
                )}
              </div>
            </div>
          ))}
          {shown.length === 0 && <div className="text-center py-12 text-[var(--ink-3)] text-sm">No delivery challans here.{canWrite && " Raise one from an order with “New Challan”."}</div>}
        </div>
      </div>

      {creating !== null && <ChallanForm saleId={creating} onClose={() => setCreating(null)} onSaved={(dc) => { setCreating(null); after(dc, `${dc.dc_no} ${dc.status === "Dispatched" ? "dispatched" : "saved as draft"}`); }} />}
      {editing && <ChallanForm challan={editing} saleId={editing.sale_id} onClose={() => setEditing(null)} onSaved={(dc) => { setEditing(null); after(dc, `${dc.dc_no} saved`); }} />}
      {dispatching && <DispatchDialog dc={dispatching} onClose={() => setDispatching(null)} onSaved={(dc) => { setDispatching(null); after(dc, `${dc.dc_no} dispatched`); }} />}
      {ewayFor && <EWayBillDialog challan={ewayFor} onClose={() => setEwayFor(null)} onChanged={load} />}
      {delivering && <DeliverDialog dc={delivering} onClose={() => setDelivering(null)} onSaved={(dc) => { setDelivering(null); after(dc, `${dc.dc_no} delivered`); }} />}
      {justSent && <SentDialog dc={justSent} onClose={() => setJustSent(null)} />}
      <style>{`.dc-btn{display:inline-flex;align-items:center;gap:.35rem;padding:.4rem .7rem;border-radius:.6rem;border:1px solid var(--border);font-size:.8rem;font-weight:500;background:#fff}
.dc-btn:hover{background:var(--surface-2)}.dc-primary{background:var(--brand);border-color:var(--brand);color:#fff}.dc-primary:hover{opacity:.92;background:var(--brand)}`}</style>
    </>
  );
}

function Sheet({ title, onClose, children, footer, testid }) {
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-end sm:items-center justify-center sm:p-4" onClick={onClose}>
      <div className="bg-white rounded-t-2xl sm:rounded-xl border w-full max-w-2xl max-h-[92vh] flex flex-col" onClick={(e) => e.stopPropagation()} data-testid={testid}>
        <div className="flex items-center justify-between px-4 sm:px-5 py-3.5 border-b">
          <h3 className="font-heading font-semibold text-base sm:text-lg">{title}</h3>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-2)]"><X size={16} /></button>
        </div>
        <div className="p-4 sm:p-5 overflow-y-auto space-y-4">{children}</div>
        {footer && <div className="px-4 sm:px-5 py-3 border-t flex flex-wrap justify-end gap-2">{footer}</div>}
      </div>
    </div>
  );
}

/** Pick an open order (when none was given), then its items and quantities still to deliver. */
function ChallanForm({ saleId, challan = null, onClose, onSaved }) {
  const [sale, setSale] = useState(saleId || "");
  const [orders, setOrders] = useState(null);
  const [find, setFind] = useState("");
  const [info, setInfo] = useState(null);
  const [qty, setQty] = useState({});
  const [typed, setTyped] = useState([{ description: "", qty: 1, unit: "Nos" }]);
  const [f, setF] = useState({ date: challan?.date || todayIST(), delivery_address: challan?.delivery_address || "", phone: challan?.phone || "",
                               contact_name: challan?.contact_name || "", vehicle_no: challan?.vehicle_no || "", driver_name: challan?.driver_name || "",
                               driver_phone: challan?.driver_phone || "", transporter: challan?.transporter || "", remarks: challan?.remarks || "",
                               delivery_by: challan?.delivery_by || "" });
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e.target.value }));

  useEffect(() => {
    if (sale) return;
    api.get("/sales").then(({ data }) => setOrders(data.filter((s) => s.delivery_status !== "Delivered" && s.stage !== "Cancelled")))
      .catch(() => setOrders([]));
  }, [sale]);
  useEffect(() => {
    if (!sale) return;
    api.get(`/delivery-challans/order/${sale}`, { skipCache: true }).then(({ data }) => {
      setInfo(data);
      const mine = Object.fromEntries((challan?.lines || []).filter((l) => l.key).map((l) => [l.key, l.qty]));
      // Editing: this challan's own quantities are free again for it.
      setQty(Object.fromEntries(data.lines.map((l) => [l.key, challan ? (mine[l.key] || 0) : l.pending])));
      if (challan && !data.has_lines) setTyped((challan.lines || []).map((l) => ({ description: l.description, qty: l.qty, unit: l.unit })));
      if (!challan) setF((p) => ({ ...p, delivery_address: p.delivery_address || data.delivery_address || "", phone: p.phone || data.phone || "" }));
    }).catch((e) => { toast.error(e?.response?.data?.detail || "Couldn't open the order"); onClose(); });
  }, [sale]); // eslint-disable-line react-hooks/exhaustive-deps

  const room = (l) => l.pending + (challan ? Number((challan.lines || []).find((x) => x.key === l.key)?.qty || 0) : 0);
  const save = async (dispatch) => {
    const lines = info.has_lines
      ? info.lines.map((l) => ({ key: l.key, qty: Number(qty[l.key] || 0) })).filter((l) => l.qty > 0)
      : typed.filter((t) => t.description.trim() && Number(t.qty) > 0).map((t) => ({ ...t, qty: Number(t.qty) }));
    if (!lines.length) return toast.error("Put at least one item with a quantity on the challan");
    if (dispatch && !f.vehicle_no.trim() && !f.driver_name.trim()) return toast.error("Add the vehicle number or the driver's name to dispatch");
    setSaving(true);
    try {
      const { data } = challan
        ? await api.put(`/delivery-challans/${challan.id}`, { ...f, lines })
        : await api.post("/delivery-challans", { ...f, sale_id: sale, lines, dispatch });
      onSaved(data);
    } catch (e) { toast.error(e?.response?.data?.detail || "Couldn't save the challan"); }
    finally { setSaving(false); }
  };

  if (!sale) {
    const s = find.trim().toLowerCase();
    const list = (orders || []).filter((o) => !s || [o.sale_no, o.customer, o.quote_ref].some((v) => String(v || "").toLowerCase().includes(s))).slice(0, 40);
    return (
      <Sheet title="New delivery challan: pick the order" onClose={onClose} testid="dc-pick-order">
        <input autoFocus value={find} onChange={(e) => setFind(e.target.value)} placeholder="Order no., customer, quotation…" className={input} data-testid="dc-order-search" />
        {orders === null ? <div className="text-sm text-[var(--ink-3)]">Loading orders…</div> : (
          <div className="divide-y border rounded-lg">
            {list.map((o) => (
              <button key={o.id} type="button" onClick={() => setSale(o.id)} className="w-full text-left px-3 py-2.5 hover:bg-[var(--surface-2)]" data-testid={`dc-order-${o.id}`}>
                <div className="text-sm font-medium">{o.customer} <span className="font-mono text-xs text-[var(--ink-3)]">{o.sale_no}</span></div>
                <div className="text-xs text-[var(--ink-3)]">{fmtDate(o.date)} · {o.division}{o.delivery_status ? ` · ${o.delivery_status}` : ""}</div>
              </button>
            ))}
            {list.length === 0 && <div className="px-3 py-4 text-sm text-[var(--ink-3)]">No open order matches.</div>}
          </div>
        )}
      </Sheet>
    );
  }
  const footer = info && (<>
    <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
    <button type="button" className="btn-ghost border" disabled={saving} onClick={() => save(false)} data-testid="dc-save-draft">{challan ? "Save" : "Save draft"}</button>
    {!challan && <button type="button" className="btn-primary disabled:opacity-60" disabled={saving} onClick={() => save(true)} data-testid="dc-save-dispatch"><Truck size={14} className="inline -mt-0.5 mr-1" />Save &amp; confirm dispatch</button>}
  </>);
  return (
    <Sheet title={challan ? `Edit ${challan.dc_no}` : "New delivery challan"} onClose={onClose} footer={footer} testid="dc-form">
      {!info ? <div className="text-sm text-[var(--ink-3)]">Loading the order…</div> : (<>
        <div className="text-sm"><span className="font-medium">{info.sale.customer}</span> <span className="font-mono text-xs text-[var(--ink-3)]">Order {info.sale.sale_no}</span>
          {info.sale.delivery_status && <span className="ml-2 text-xs text-[var(--ink-3)]">{info.sale.delivery_status}</span>}</div>
        <div>
          <span className={lbl}>Items to send</span>
          {info.has_lines ? (
            <div className="border rounded-lg divide-y">
              {info.lines.map((l) => (
                <div key={l.key} className="px-3 py-2 flex items-center gap-3" data-testid={`dc-line-${l.key}`}>
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-medium truncate">{l.description}</div>
                    <div className="text-[11px] text-[var(--ink-3)] truncate">{[l.group, l.size, l.specs].filter(Boolean).join(" · ")}</div>
                    <div className="text-[11px] text-[var(--ink-3)]">Ordered {qtyText(l.ordered)} · on challans {qtyText(l.on_challans)} · <b>{qtyText(room(l))} to send</b></div>
                  </div>
                  <input type="number" inputMode="decimal" min="0" max={room(l)} step="any" aria-label={`Quantity of ${l.description}`}
                         value={qty[l.key] ?? 0} disabled={room(l) <= 0}
                         onChange={(e) => setQty((p) => ({ ...p, [l.key]: Math.max(0, Math.min(room(l), Number(e.target.value) || 0)) }))}
                         className="w-20 px-2 py-1.5 rounded-lg border border-[var(--border)] text-sm text-right disabled:opacity-50" data-testid={`dc-qty-${l.key}`} />
                  <span className="text-xs text-[var(--ink-3)] w-8">{l.unit}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="space-y-2">
              <p className="text-xs text-[var(--ink-3)]">This order has no item lines (it was loaded from a sheet). Type what goes on the challan.</p>
              {typed.map((t, i) => (
                <div key={i} className="flex gap-2">
                  <input value={t.description} onChange={(e) => setTyped((p) => p.map((x, j) => j === i ? { ...x, description: e.target.value } : x))} placeholder="Item" className={`${input} flex-1`} aria-label="Item" />
                  <input type="number" min="0" step="any" value={t.qty} onChange={(e) => setTyped((p) => p.map((x, j) => j === i ? { ...x, qty: e.target.value } : x))} className="w-20 px-2 py-2 rounded-lg border text-sm text-right" aria-label="Quantity" />
                  <input value={t.unit} onChange={(e) => setTyped((p) => p.map((x, j) => j === i ? { ...x, unit: e.target.value } : x))} className="w-16 px-2 py-2 rounded-lg border text-sm" aria-label="Unit" />
                </div>
              ))}
              <button type="button" className="text-xs font-medium text-[var(--brand)] inline-flex items-center gap-1" onClick={() => setTyped((p) => [...p, { description: "", qty: 1, unit: "Nos" }])}><Plus size={12} /> Add item</button>
            </div>
          )}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div><label className={lbl} htmlFor="dc-date">Date</label><input id="dc-date" type="date" value={f.date} onChange={set("date")} className={input} /></div>
          <div><label className={lbl} htmlFor="dc-phone">Customer phone</label><input id="dc-phone" inputMode="tel" value={f.phone} onChange={set("phone")} className={input} /></div>
          <div className="sm:col-span-2"><label className={lbl} htmlFor="dc-addr">Deliver to (site address)</label><textarea id="dc-addr" rows={2} value={f.delivery_address} onChange={set("delivery_address")} className={input} /></div>
          <div className="sm:col-span-2">
            <span className={lbl}>Our person delivering it</span>
            <StaffPicker value={f.delivery_by} onChange={(v) => setF((p) => ({ ...p, delivery_by: v || "" }))}
              placeholder="The company's delivery person" testId="dc-delivery-by" />
            <p className="text-[11px] text-[var(--ink-3)] mt-1">They get the "pack and load" and "deliver" steps as tasks on their day.</p>
          </div>
          <div><label className={lbl} htmlFor="dc-contact">Site contact</label><input id="dc-contact" value={f.contact_name} onChange={set("contact_name")} className={input} /></div>
          <div><label className={lbl} htmlFor="dc-veh">Vehicle no.</label><input id="dc-veh" value={f.vehicle_no} onChange={set("vehicle_no")} className={input} placeholder="TS09 AB 1234" data-testid="dc-vehicle" /></div>
          <div><label className={lbl} htmlFor="dc-drv">Driver</label><input id="dc-drv" value={f.driver_name} onChange={set("driver_name")} className={input} data-testid="dc-driver" /></div>
          <div><label className={lbl} htmlFor="dc-drvph">Driver phone</label><input id="dc-drvph" inputMode="tel" value={f.driver_phone} onChange={set("driver_phone")} className={input} /></div>
          <div className="sm:col-span-2"><label className={lbl} htmlFor="dc-tr">Transporter (optional)</label><input id="dc-tr" value={f.transporter} onChange={set("transporter")} className={input} /></div>
          <div className="sm:col-span-2"><label className={lbl} htmlFor="dc-rem">Remarks</label><textarea id="dc-rem" rows={2} value={f.remarks} onChange={set("remarks")} className={input} placeholder="Fragile, deliver after 10 am…" /></div>
        </div>
      </>)}
    </Sheet>
  );
}

function DispatchDialog({ dc, onClose, onSaved }) {
  const [f, setF] = useState({ vehicle_no: dc.vehicle_no || "", driver_name: dc.driver_name || "", driver_phone: dc.driver_phone || "", transporter: dc.transporter || "" });
  const [saving, setSaving] = useState(false);
  const go = async () => {
    if (!f.vehicle_no.trim() && !f.driver_name.trim()) return toast.error("Add the vehicle number or the driver's name");
    setSaving(true);
    try { onSaved((await api.post(`/delivery-challans/${dc.id}/dispatch`, f)).data); }
    catch (e) { toast.error(e?.response?.data?.detail || "Couldn't dispatch"); }
    finally { setSaving(false); }
  };
  return (
    <Sheet title={`Confirm dispatch: ${dc.dc_no}`} onClose={onClose} testid="dc-dispatch-dialog"
           footer={<><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
             <button type="button" className="btn-primary disabled:opacity-60" disabled={saving} onClick={go} data-testid="dc-dispatch-confirm">{saving ? "Confirming…" : "Confirm dispatch"}</button></>}>
      <div className="text-sm">{dc.customer} · {(dc.lines || []).length} items · {qtyText(totalQty(dc))} qty</div>
      <ul className="text-xs text-[var(--ink-2)] list-disc pl-5">{(dc.lines || []).map((l, i) => <li key={i}>{l.description} × {qtyText(l.qty)} {l.unit}</li>)}</ul>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {[["vehicle_no", "Vehicle no."], ["driver_name", "Driver"], ["driver_phone", "Driver phone"], ["transporter", "Transporter"]].map(([k, l]) => (
          <div key={k}><label className={lbl} htmlFor={`dd-${k}`}>{l}</label>
            <input id={`dd-${k}`} value={f[k]} onChange={(e) => setF((p) => ({ ...p, [k]: e.target.value }))} className={input} data-testid={`dd-${k}`} /></div>
        ))}
      </div>
      <p className="text-xs text-[var(--ink-3)]">Confirming locks the items and quantities and gives the challan a link you can send on WhatsApp.</p>
    </Sheet>
  );
}

function DeliverDialog({ dc, onClose, onSaved }) {
  const [f, setF] = useState({ received_by: "", received_phone: "", delivered_date: todayIST(), receipt_remarks: "" });
  const [file, setFile] = useState(null);
  const [saving, setSaving] = useState(false);
  const go = async () => {
    if (!f.received_by.trim()) return toast.error("Who received the goods?");
    const form = new FormData();
    Object.entries(f).forEach(([k, v]) => form.append(k, v));
    if (file) form.append("file", file);
    setSaving(true);
    try { onSaved((await api.post(`/delivery-challans/${dc.id}/deliver`, form)).data); }
    catch (e) { toast.error(e?.response?.data?.detail || "Couldn't confirm receipt"); }
    finally { setSaving(false); }
  };
  return (
    <Sheet title={`Confirm receipt: ${dc.dc_no}`} onClose={onClose} testid="dc-deliver-dialog"
           footer={<><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
             <button type="button" className="btn-primary disabled:opacity-60" disabled={saving} onClick={go} data-testid="dc-deliver-confirm">{saving ? "Saving…" : "Confirm delivered"}</button></>}>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div><label className={lbl} htmlFor="dl-by">Received by *</label><input id="dl-by" value={f.received_by} onChange={(e) => setF({ ...f, received_by: e.target.value })} className={input} data-testid="dl-received-by" /></div>
        <div><label className={lbl} htmlFor="dl-ph">Their phone</label><input id="dl-ph" inputMode="tel" value={f.received_phone} onChange={(e) => setF({ ...f, received_phone: e.target.value })} className={input} /></div>
        <div><label className={lbl} htmlFor="dl-date">Delivered on</label><input id="dl-date" type="date" value={f.delivered_date} onChange={(e) => setF({ ...f, delivered_date: e.target.value })} className={input} /></div>
        <div className="sm:col-span-2"><label className={lbl} htmlFor="dl-rem">Remarks (damage, shortage…)</label><textarea id="dl-rem" rows={2} value={f.receipt_remarks} onChange={(e) => setF({ ...f, receipt_remarks: e.target.value })} className={input} /></div>
        <div className="sm:col-span-2">
          <span className={lbl}>Signed challan (photo or PDF)</span>
          <label className="flex items-center gap-2 px-3 py-2.5 rounded-lg border border-dashed border-[var(--border)] text-sm cursor-pointer hover:bg-[var(--surface-2)]">
            <Camera size={16} /> <span className="truncate">{file ? file.name : "Take a photo or choose a file"}</span>
            <input type="file" accept="image/*,application/pdf" capture="environment" className="hidden" onChange={(e) => setFile(e.target.files?.[0] || null)} data-testid="dl-file" />
          </label>
        </div>
      </div>
    </Sheet>
  );
}

function SentDialog({ dc, onClose }) {
  const link = publicChallanUrl(dc.share_token);
  const copy = () => navigator.clipboard?.writeText(link).then(() => toast.success("Link copied")).catch(() => toast.error("Couldn't copy"));
  return (
    <Sheet title={`${dc.dc_no} dispatched`} onClose={onClose} testid="dc-sent"
           footer={<button type="button" className="btn-ghost" onClick={onClose}>Done</button>}>
      <p className="text-sm">Send the customer the challan so they know what is coming.</p>
      {dc.phone ? (
        <a href={waHref(dc.phone, waText(dc))} target="_blank" rel="noreferrer" className="btn-primary inline-flex items-center gap-2" data-testid="dc-sent-wa"><MessageCircle size={16} /> Send on WhatsApp to {dc.phone}</a>
      ) : <p className="text-xs text-[var(--ink-3)]">No customer phone on this challan. Copy the link and send it yourself.</p>}
      <button type="button" onClick={copy} className="btn-ghost border inline-flex items-center gap-2 ml-0 sm:ml-2">Copy link</button>
    </Sheet>
  );
}
