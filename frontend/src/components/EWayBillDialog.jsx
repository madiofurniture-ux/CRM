import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Download, Printer, X } from "lucide-react";
import api, { formatApiError } from "@/lib/api";
import { inrFull, fmtDate } from "@/lib/format";
import { GST_STATES } from "@/lib/gstPlaces";

/** E-way bill for one issued tax invoice or one delivery challan (docs/EWAY_BILL.md). Part A comes from the document
 * and Master Data → Company & GST (a challan is valued at its order's selling rates); Part B (transport) is typed here. "Download NIC JSON" gives the file for bulk upload at ewaybillgst.gov.in;
 * the number the portal gives is typed back so the bill shows as Generated with its validity. The server runs every
 * check again and refuses the file while anything is missing. */

// Goods value counted for the e-way bill limit: the invoice total less service lines (SAC 99…), with their GST.
export function ewayRequirement(inv, threshold) {
  let value = Number(inv?.total) || 0;
  for (const it of inv?.line_items || []) {
    if (String(it.hsn || "").startsWith("99")) {
      const amt = (it.qty || 0) * (it.rate || 0) * (1 - (it.discount_pct || 0) / 100);
      value -= amt * (1 + (it.tax_pct || 0) / 100);
    }
  }
  const limit = Number(threshold) || 50000;
  return { required: inv?.status !== "Cancelled" && value > limit, value, limit };
}

const MODES = ["Road", "Rail", "Air", "Ship"];
// The sub-types the portal takes with each document (backend eway_bill.ALLOWED_DOCS).
const SUB_TYPES = {
  "Tax Invoice": { Outward: ["Supply", "Others"], Inward: ["Supply", "Others"] },
  "Delivery Challan": {
    Outward: ["Others", "Job Work", "For Own Use", "Exhibition or Fairs", "Line Sales", "Recipient Not Known"],
    Inward: ["Others", "Sales Return", "For Own Use", "Exhibition or Fairs"],
  },
};
const STEPS = ["Draft", "JSON Exported", "Generated"];
// Reasons the portal offers (backend _EWAY_EXTEND_REASONS) and common cancel reasons.
const EXTEND_REASONS = ["Transshipment", "Accident", "Natural Calamity", "Law and Order Situation", "Others"];
const CANCEL_REASONS = ["Order cancelled", "Data entry mistake", "Duplicate", "Goods not sent"];
const EXPIRY_TONE = { Valid: "bg-emerald-50 text-emerald-800 border-emerald-300", "Expiring soon": "bg-amber-50 text-amber-900 border-amber-300",
  Expired: "bg-[var(--danger-soft)] text-[var(--danger)] border-[var(--danger)]", Delivered: "bg-[var(--surface-2)] text-[var(--ink-2)] border-[var(--border)]" };

/** A small chip for lists: number, and how it stands against its validity. */
export function EwayChip({ row }) {
  if (!row) return null;
  if (row.status !== "Generated") {
    return <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-[var(--surface-2)] text-[var(--ink-3)]">EWB {row.status}</span>;
  }
  const state = row.expiry?.state || "Valid";
  const tone = EXPIRY_TONE[state] || EXPIRY_TONE.Valid;
  const title = state === "Delivered" ? "Goods delivered" : `Valid until ${new Date(row.valid_until).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })}`;
  return (
    <span className={`text-[10px] px-1.5 py-0.5 rounded-full border font-mono ${tone}`} title={title} data-testid="eway-chip">
      EWB {row.ewb_no}{state !== "Valid" && state !== "Delivered" ? ` · ${state}` : ""}
    </span>
  );
}

export default function EWayBillDialog({ invoice, challan, onClose, onChanged }) {
  const doc = invoice || challan;
  const base = invoice ? `/invoices/${invoice.id}/eway-bill` : `/delivery-challans/${challan.id}/eway-bill`;
  const [view, setView] = useState(null);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState("");
  const [ewbNo, setEwbNo] = useState("");
  const [ewbAt, setEwbAt] = useState("");
  const [printing, setPrinting] = useState(false);
  const [panel, setPanel] = useState("");            // "cancel" | "extend": the inline form that is open
  const [cancelWhy, setCancelWhy] = useState("");
  const [ext, setExt] = useState({ valid_until: "", reason: "Transshipment", remarks: "", remaining_km: "", vehicle_no: "" });

  const take = (data) => {
    setView(data);
    const e = data.eway_bill;
    setForm({ ...e, ship_to: { ...(e.ship_to || {}) } });
  };
  useEffect(() => {
    api.get(base, { skipCache: true }).then(({ data }) => take(data))
      .catch((e) => { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't open the e-way bill"); onClose(); });
  }, [doc.id]);  // eslint-disable-line react-hooks/exhaustive-deps

  if (!view || !form) return null;
  const ewb = view.eway_bill;
  const generated = ewb.status === "Generated";
  const cancelled = ewb.status === "Cancelled";
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const setShip = (k, v) => setForm((f) => ({ ...f, ship_to: { ...f.ship_to, [k]: v } }));
  const inv = view.document || view.invoice;
  const isChallan = view.kind === "challan";
  const subTypes = SUB_TYPES[form.doc_type]?.[form.supply_type] || SUB_TYPES["Tax Invoice"].Outward;
  const exp = view.expiry;
  const place = (view.places || []).find((p) => p.id === form.dispatch_place_id);

  const body = () => {
    const b = { trans_mode: form.trans_mode, distance_km: Number(form.distance_km) || 0, transporter_name: form.transporter_name || "",
      transporter_id: form.transporter_id || "", vehicle_no: form.vehicle_no || "", vehicle_type: form.vehicle_type || "Regular",
      trans_doc_no: form.trans_doc_no || "", trans_doc_date: form.trans_doc_date || "" };
    if (!generated) Object.assign(b, { dispatch_place_id: form.dispatch_place_id || null, ship_to: form.ship_to,
      sub_supply_type: form.sub_supply_type, sub_supply_desc: form.sub_supply_desc || "", supply_type: form.supply_type,
      ...(isChallan ? {} : { doc_type: form.doc_type }) });
    return b;
  };
  const call = async (label, fn) => {
    setBusy(label);
    try { await fn(); onChanged?.(); }
    catch (e) {
      const d = e.response?.data?.detail;
      if (d?.errors) { setView((v) => ({ ...v, errors: d.errors })); toast.error(d.message || "Fix the problems listed first"); }
      else toast.error(formatApiError(d) || "Something went wrong");
    } finally { setBusy(""); }
  };
  const save = () => call("save", async () => {
    const { data } = await api.put(base, body());
    take(data);
    toast.success(data.errors.length ? "Saved. A few details are still missing." : "Saved");
  });
  const download = () => call("json", async () => {
    const { data: saved } = await api.put(base, body());
    take(saved);
    const { data } = await api.post(`${base}/export`);
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `EWB-${String(inv.invoice_no || (isChallan ? "challan" : "invoice")).replace(/[^A-Za-z0-9-]+/g, "-")}.json`;
    a.click();
    URL.revokeObjectURL(url);
    const { data: fresh } = await api.get(base, { skipCache: true });
    take(fresh);
    toast.success("File downloaded. Upload it at ewaybillgst.gov.in (Generate → Bulk), then type the number here.");
  });
  const markGenerated = () => call("gen", async () => {
    const at = ewbAt ? new Date(ewbAt).toISOString() : "";
    const { data } = await api.post(`${base}/generated`, { ewb_no: ewbNo, ewb_date: at });
    take(data);
    toast.success(`E-way bill ${data.eway_bill.ewb_no} recorded`);
  });
  const cancel = () => call("cancel", async () => {
    const { data } = await api.post(`${base}/cancel`, { reason: cancelWhy.trim() });
    take(data);
    setPanel("");
    setCancelWhy("");
    toast.success(generated ? "E-way bill marked cancelled" : "Downloaded file dropped");
  });
  const extend = () => call("extend", async () => {
    const { data } = await api.post(`${base}/extend`, {
      valid_until: ext.valid_until, reason: ext.reason, remarks: ext.remarks,
      remaining_km: ext.remaining_km === "" ? null : Number(ext.remaining_km), vehicle_no: ext.vehicle_no || null });
    take(data);
    setPanel("");
    toast.success("Extension recorded");
  });
  const renew = () => call("renew", async () => {
    const { data } = await api.post(`${base}/renew`);
    take(data);
    toast.success("New e-way bill started. Fix what was wrong, then download the file again.");
  });
  // The portal lets a generated bill be cancelled only within 24 hours of generation.
  const hoursSinceMade = ewb.ewb_date ? (Date.now() - new Date(ewb.ewb_date).getTime()) / 36e5 : 0;
  const cancelClosed = generated && hoursSinceMade > 24;

  if (printing) return <EWaySlip view={view} onClose={() => setPrinting(false)} />;

  const field = "w-full px-2.5 py-1.5 rounded-md border border-[var(--border)] bg-white text-sm disabled:bg-[var(--surface-2)]";
  const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
  const req = view.requirement;
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-stretch sm:items-center justify-center p-0 sm:p-2 md:p-4" onClick={onClose}>
      <div className="bg-white sm:rounded-xl border w-full max-w-3xl h-full sm:h-auto sm:max-h-[95vh] flex flex-col" onClick={(e) => e.stopPropagation()} data-testid="eway-dialog">
        <div className="flex items-center justify-between gap-2 px-4 sm:px-5 py-3 sm:py-4 border-b">
          <div>
            <h3 className="font-heading font-semibold text-lg">E-way bill · {inv.invoice_no}</h3>
            <div className="text-xs text-[var(--ink-3)]">{inv.customer} · {inrFull(inv.total)} · {fmtDate(inv.date)}</div>
          </div>
          <button onClick={onClose} className="p-2 rounded-md hover:bg-[var(--surface-hover)] shrink-0" aria-label="Close"><X size={18} /></button>
        </div>
        <div className="p-4 sm:p-5 overflow-y-auto flex-1 space-y-5">
          <div className="flex flex-wrap items-center gap-2 text-xs" data-testid="eway-status">
            {cancelled ? <span className="px-2 py-0.5 rounded-full bg-[var(--danger-soft)] text-[var(--danger)] font-semibold">Cancelled</span>
              : STEPS.map((s) => (
                <span key={s} className={`px-2 py-0.5 rounded-full ${s === ewb.status ? "bg-[var(--brand)] text-white font-semibold" : "bg-[var(--surface-2)] text-[var(--ink-3)]"}`}>{s}</span>
              ))}
            <span className="text-[var(--ink-3)]">
              {req.required ? `Needed: goods worth ${inrFull(req.value)} are above ${inrFull(req.threshold)}.`
                : `Goods worth ${inrFull(req.value)}, under ${inrFull(req.threshold)}: not needed by value.`}
              {req.interstate ? " Interstate supply." : ""}
            </span>
          </div>
          {generated && (
            <div className={`rounded-lg border px-4 py-3 text-sm ${EXPIRY_TONE[exp?.state] || EXPIRY_TONE.Valid}`} data-testid="eway-generated">
              E-way bill <b className="font-mono">{ewb.ewb_no}</b>, valid until <b>{new Date(ewb.valid_until).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })}</b>
              {exp?.state === "Expired" && " has expired."}
              {exp?.state === "Expiring soon" && ` expires in about ${Math.max(0, Math.round(exp.hours_left))} hours.`}
              {exp?.state === "Delivered" && ". The goods have been delivered."}
              {(!exp?.state || exp.state === "Valid") && "."}
              {exp?.can_extend && " If the goods are still on the way, extend it on the portal (Part B → Extend validity) and record the new validity here."}
              {ewb.extensions?.length > 0 && ` Extended ${ewb.extensions.length === 1 ? "once" : `${ewb.extensions.length} times`}.`}
              {" "}Only the transport can change now; change the vehicle on the portal too.
            </div>
          )}
          {cancelled && (
            <div className="rounded-lg border border-[var(--danger)] bg-[var(--danger-soft)] px-4 py-3 text-sm text-[var(--danger)] flex flex-wrap items-center gap-3 justify-between" data-testid="eway-cancelled">
              <span>Cancelled{ewb.ewb_no ? <> · <b className="font-mono">{ewb.ewb_no}</b></> : ""}{ewb.cancel_reason ? ` · ${ewb.cancel_reason}` : ""}. If the goods still have to move, start a new bill; the portal gives a new number.</span>
              <button className="btn-primary text-sm" disabled={!!busy} onClick={renew} data-testid="eway-renew">{busy === "renew" ? "Starting…" : "Start a new e-way bill"}</button>
            </div>
          )}
          {ewb.previous_bills?.length > 0 && (
            <div className="text-xs text-[var(--ink-3)]" data-testid="eway-previous">
              Earlier bills on this {isChallan ? "challan" : "invoice"}: {ewb.previous_bills.map((b) => `${b.ewb_no || "not generated"} (cancelled${b.cancel_reason ? `: ${b.cancel_reason}` : ""})`).join(", ")}
            </div>
          )}
          {view.notes?.length > 0 && (
            <div className="rounded-lg border border-sky-300 bg-sky-50 px-4 py-3 text-sm text-sky-900" data-testid="eway-notes">
              {view.notes.map((n) => <div key={n}>{n}</div>)}
            </div>
          )}

          <section className="space-y-3">
            <div className="text-sm font-semibold">Part A · from the {isChallan ? "delivery challan" : "invoice"}</div>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-3 text-sm">
              <Info l="Supplier GSTIN" v={view.company.gstin || "Not set in Master Data"} warn={!view.company.gstin} />
              <Info l="Recipient GSTIN" v={inv.gstin || "URP (unregistered)"} />
              <Info l="Place of supply" v={inv.place_of_supply} />
              <Info l="Document" v={`${form.doc_type} ${inv.invoice_no} · ${fmtDate(inv.date)}`} />
              <Info l={isChallan ? "Taxable value (order rates)" : "Taxable value"} v={inrFull(inv.subtotal)} />
              <Info l={inv.is_igst ? "IGST" : "CGST + SGST"} v={inrFull(inv.is_igst ? inv.igst : (inv.cgst || 0) + (inv.sgst || 0))} />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
              <label className={lbl}>Supply type
                <select className={field} value={form.supply_type} disabled={generated || cancelled}
                        onChange={(e) => { const st = e.target.value; setForm((f) => ({ ...f, supply_type: st,
                          sub_supply_type: (SUB_TYPES[f.doc_type]?.[st] || []).includes(f.sub_supply_type) ? f.sub_supply_type : (SUB_TYPES[f.doc_type]?.[st] || ["Supply"])[0] })); }}>
                  <option>Outward</option><option>Inward</option>
                </select>
              </label>
              <label className={lbl}>Sub-type
                <select className={field} value={form.sub_supply_type} disabled={generated || cancelled} onChange={(e) => set("sub_supply_type", e.target.value)} data-testid="eway-subtype">
                  {!subTypes.includes(form.sub_supply_type) && <option>{form.sub_supply_type}</option>}
                  {subTypes.map((s) => <option key={s}>{s}</option>)}
                </select>
              </label>
              {form.sub_supply_type === "Others" && (
                <label className={lbl}>Describe the supply
                  <input className={field} maxLength={20} placeholder="Delivery to buyer" value={form.sub_supply_desc || ""} disabled={generated || cancelled}
                         onChange={(e) => set("sub_supply_desc", e.target.value)} data-testid="eway-subdesc" />
                </label>
              )}
              <label className={lbl}>Dispatch from
                <select className={field} value={form.dispatch_place_id || ""} disabled={generated || cancelled}
                        onChange={(e) => set("dispatch_place_id", e.target.value)} data-testid="eway-dispatch">
                  {!(view.places || []).length && <option value="">Add dispatch places in Master Data</option>}
                  {(view.places || []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.pincode ? ` · ${p.pincode}` : ""}</option>)}
                </select>
              </label>
            </div>
            {place && <div className="text-xs text-[var(--ink-3)]">{[place.address1, place.address2, place.place, place.pincode, place.state].filter(Boolean).join(", ")}</div>}
            <div className="text-xs font-semibold text-[var(--ink-2)]">Ship to <span className="font-normal text-[var(--ink-3)]">(leave the name empty to deliver to the billing address and customer)</span></div>
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
              {[["name", "Name, if not the buyer"], ["address1", "Address line 1"], ["address2", "Address line 2"], ["place", "City"], ["pincode", "PIN code"]].map(([k, l]) => (
                <label key={k} className={lbl}>{l}
                  <input className={field} value={form.ship_to?.[k] || ""} disabled={generated || cancelled} maxLength={k === "pincode" ? 6 : 120}
                         onChange={(e) => setShip(k, e.target.value)} data-testid={`eway-ship-${k}`} />
                </label>
              ))}
              <label className={lbl}>State
                <select className={field} value={form.ship_to?.state || ""} disabled={generated || cancelled} onChange={(e) => setShip("state", e.target.value)}>
                  <option value="">Same as place of supply</option>
                  {GST_STATES.map((s) => <option key={s}>{s}</option>)}
                </select>
              </label>
            </div>
          </section>

          <section className="space-y-3">
            <div className="text-sm font-semibold">Part B · transport</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
              <label className={lbl}>Mode
                <select className={field} value={form.trans_mode} disabled={cancelled} onChange={(e) => set("trans_mode", e.target.value)}>
                  {MODES.map((m) => <option key={m}>{m}</option>)}
                </select>
              </label>
              <label className={lbl}>Distance (km)
                <input type="number" min="1" max="4000" className={field} value={form.distance_km || ""} disabled={cancelled}
                       onChange={(e) => set("distance_km", e.target.value)} data-testid="eway-distance" />
                {view.distance_hint && !cancelled && Number(form.distance_km) !== view.distance_hint && (
                  <button type="button" className="mt-1 text-[11px] normal-case tracking-normal font-normal text-[var(--brand)] underline"
                          onClick={() => set("distance_km", view.distance_hint)} data-testid="eway-distance-hint">
                    Last time between these PIN codes: {view.distance_hint} km
                  </button>
                )}
              </label>
              <label className={lbl}>Vehicle type
                <select className={field} value={form.vehicle_type} disabled={cancelled} onChange={(e) => set("vehicle_type", e.target.value)}>
                  <option value="Regular">Regular</option><option value="ODC">Over-dimensional cargo (ODC)</option>
                </select>
              </label>
              <label className={lbl}>Vehicle number
                <input className={`${field} font-mono uppercase`} placeholder="TS09AB1234" value={form.vehicle_no || ""} disabled={cancelled}
                       onChange={(e) => set("vehicle_no", e.target.value.toUpperCase())} data-testid="eway-vehicle" />
              </label>
              <label className={lbl}>Transporter name
                <input className={field} value={form.transporter_name || ""} disabled={cancelled} onChange={(e) => set("transporter_name", e.target.value)} />
              </label>
              <label className={lbl}>Transporter ID (GSTIN)
                <input className={`${field} font-mono uppercase`} maxLength={15} value={form.transporter_id || ""} disabled={cancelled}
                       onChange={(e) => set("transporter_id", e.target.value.toUpperCase())} />
              </label>
              <label className={lbl}>LR / RR / AWB no
                <input className={field} maxLength={15} value={form.trans_doc_no || ""} disabled={cancelled} onChange={(e) => set("trans_doc_no", e.target.value)} />
              </label>
              <label className={lbl}>LR date
                <input type="date" className={field} value={form.trans_doc_date || ""} disabled={cancelled} onChange={(e) => set("trans_doc_date", e.target.value)} />
              </label>
            </div>
          </section>

          {view.errors?.length > 0 && !cancelled && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900" data-testid="eway-errors">
              <div className="font-semibold mb-1">Before the file can be downloaded</div>
              <ul className="list-disc pl-5 space-y-0.5">{view.errors.map((e) => <li key={e}>{e}</li>)}</ul>
            </div>
          )}

          {!generated && !cancelled && ewb.status === "JSON Exported" && (
            <section className="space-y-2" data-testid="eway-record">
              <div className="text-sm font-semibold">After uploading on the portal</div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
                <label className={lbl}>E-way bill number
                  <input className={`${field} font-mono`} inputMode="numeric" maxLength={14} placeholder="12 digits" value={ewbNo}
                         onChange={(e) => setEwbNo(e.target.value)} data-testid="eway-no" />
                </label>
                <label className={lbl}>Generated on
                  <input type="datetime-local" className={field} value={ewbAt} onChange={(e) => setEwbAt(e.target.value)} />
                </label>
                <button className="btn-primary text-sm disabled:opacity-60" disabled={!!busy || !ewbNo} onClick={markGenerated} data-testid="eway-mark-generated">
                  {busy === "gen" ? "Saving…" : "Record number"}
                </button>
              </div>
            </section>
          )}
          {panel === "extend" && generated && (
            <section className="rounded-lg border border-[var(--border)] p-4 space-y-3" data-testid="eway-extend-panel">
              <div className="text-sm font-semibold">Record an extension done on the portal</div>
              <div className="text-xs text-[var(--ink-3)]">The portal opens Extend validity from 8 hours before to 8 hours after the bill expires. Type the new validity it shows.</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className={lbl}>New valid until
                  <input type="datetime-local" className={field} value={ext.valid_until} onChange={(e) => setExt((x) => ({ ...x, valid_until: e.target.value }))} data-testid="eway-extend-until" />
                </label>
                <label className={lbl}>Reason
                  <select className={field} value={ext.reason} onChange={(e) => setExt((x) => ({ ...x, reason: e.target.value }))} data-testid="eway-extend-reason">
                    {EXTEND_REASONS.map((r) => <option key={r}>{r}</option>)}
                  </select>
                </label>
                <label className={lbl}>Distance left (km)
                  <input type="number" min="0" max="4000" className={field} value={ext.remaining_km} onChange={(e) => setExt((x) => ({ ...x, remaining_km: e.target.value }))} />
                </label>
                <label className={lbl}>Vehicle now (if changed)
                  <input className={`${field} font-mono uppercase`} placeholder={ewb.vehicle_no || "TS09AB1234"} value={ext.vehicle_no} onChange={(e) => setExt((x) => ({ ...x, vehicle_no: e.target.value }))} />
                </label>
                <label className={`${lbl} sm:col-span-2`}>Remarks{ext.reason === "Others" ? " (needed)" : ""}
                  <input className={field} maxLength={100} value={ext.remarks} onChange={(e) => setExt((x) => ({ ...x, remarks: e.target.value }))} />
                </label>
              </div>
              <div className="flex flex-wrap justify-end gap-2">
                <button className="btn-ghost text-sm" onClick={() => setPanel("")}>Back</button>
                <button className="btn-primary text-sm disabled:opacity-60" disabled={!!busy || !ext.valid_until || (ext.reason === "Others" && !ext.remarks.trim())} onClick={extend} data-testid="eway-extend-save">
                  {busy === "extend" ? "Saving…" : "Record extension"}
                </button>
              </div>
            </section>
          )}
          {panel === "cancel" && (generated || ewb.status === "JSON Exported") && (
            <section className="rounded-lg border border-[var(--danger)] p-4 space-y-3" data-testid="eway-cancel-panel">
              <div className="text-sm font-semibold">{generated ? "Record a cancellation done on the portal" : "Drop the downloaded file"}</div>
              {cancelClosed ? (
                <div className="text-sm text-[var(--danger)]">It was generated more than 24 hours ago, so the portal won't cancel it. If the goods won't move, let it expire, or ask the buyer to reject it on the portal within 72 hours.</div>
              ) : (
                <>
                  {generated && <div className="text-xs text-[var(--ink-3)]">The portal allows cancelling within 24 hours of generation. Cancel there first, then record it here.</div>}
                  <div className="flex flex-wrap gap-2">
                    {CANCEL_REASONS.map((r) => (
                      <button key={r} type="button" onClick={() => setCancelWhy(r)}
                              className={`text-xs px-2.5 py-1 rounded-full border ${cancelWhy === r ? "border-[var(--danger)] text-[var(--danger)] font-semibold" : "border-[var(--border)] text-[var(--ink-2)]"}`}>{r}</button>
                    ))}
                  </div>
                  <input className={field} maxLength={200} placeholder="Why it was cancelled" value={cancelWhy} onChange={(e) => setCancelWhy(e.target.value)} data-testid="eway-cancel-reason" />
                </>
              )}
              <div className="flex flex-wrap justify-end gap-2">
                <button className="btn-ghost text-sm" onClick={() => setPanel("")}>Back</button>
                {!cancelClosed && (
                  <button className="btn-primary text-sm bg-[var(--danger)] disabled:opacity-60" disabled={!!busy || !cancelWhy.trim()} onClick={cancel} data-testid="eway-cancel-save">
                    {busy === "cancel" ? "Saving…" : generated ? "Mark cancelled" : "Drop file"}
                  </button>
                )}
              </div>
            </section>
          )}
        </div>
        <div className="px-4 sm:px-5 py-3 sm:py-4 border-t flex flex-wrap justify-end gap-2">
          {(generated || ewb.status === "JSON Exported") && panel !== "cancel" && (
            <button className="btn-ghost text-sm text-[var(--danger)]" disabled={!!busy} onClick={() => setPanel("cancel")} data-testid="eway-cancel">
              {generated ? "Mark cancelled" : "Drop file"}
            </button>
          )}
          {generated && panel !== "extend" && <button className="btn-ghost text-sm" disabled={!!busy} onClick={() => setPanel("extend")} data-testid="eway-extend">Record extension</button>}
          {generated && <button className="btn-ghost text-sm" onClick={() => setPrinting(true)} data-testid="eway-print"><Printer size={14} />Print slip</button>}
          {!cancelled && <button className="btn-ghost text-sm" disabled={!!busy} onClick={save} data-testid="eway-save">{busy === "save" ? "Saving…" : "Save"}</button>}
          {!generated && !cancelled && (
            <button className="btn-primary text-sm disabled:opacity-60" disabled={!!busy} onClick={download} data-testid="eway-json">
              <Download size={14} />{busy === "json" ? "Preparing…" : "Download NIC E-Way Bill JSON"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function Info({ l, v, warn }) {
  return (
    <div>
      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">{l}</div>
      <div className={`font-mono text-xs ${warn ? "text-amber-700" : ""}`}>{v}</div>
    </div>
  );
}

function EWaySlip({ view, onClose }) {
  useEffect(() => {
    document.body.classList.add("printing");
    return () => document.body.classList.remove("printing");
  }, []);
  const e = view.eway_bill;
  const inv = view.document || view.invoice;
  const place = (view.places || []).find((p) => p.id === e.dispatch_place_id) || {};
  const ship = e.ship_to || {};
  const row = (l, v) => <tr><td className="py-1 pr-4 text-[var(--ink-3)] align-top">{l}</td><td className="py-1 font-medium">{v || "—"}</td></tr>;
  const ist = (iso) => (iso ? new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" }) : "");
  return (
    <div className="fixed inset-0 bg-white z-[60] overflow-auto print-view">
      <div className="max-w-2xl mx-auto p-8 print:p-0" id="print-area" data-testid="eway-slip">
        <div className="text-[10px] uppercase tracking-widest text-[var(--ink-3)] font-semibold">E-Way Bill</div>
        <div className="font-heading font-bold text-2xl font-mono">{e.ewb_no}</div>
        <div className="text-sm text-[var(--ink-2)] mb-6">Generated {ist(e.ewb_date)} · Valid until {ist(e.valid_until)} · {e.status}</div>
        <table className="w-full text-sm">
          <tbody>
            {row("Supplier", `${view.company.legal_name || view.company.name} · GSTIN ${view.company.gstin}`)}
            {row("Dispatch from", [place.name, place.address1, place.address2, place.place, place.pincode, place.state].filter(Boolean).join(", "))}
            {row("Recipient", `${inv.customer} · GSTIN ${inv.gstin || "URP"}`)}
            {row("Ship to", [ship.name, ship.address1 || inv.billing_address, ship.address2, ship.place, ship.pincode, ship.state || inv.place_of_supply].filter(Boolean).join(", "))}
            {row("Document", `${e.doc_type} ${inv.invoice_no} dated ${fmtDate(inv.date)}`)}
            {row("Supply", [e.supply_type, e.sub_supply_type, e.sub_supply_type === "Others" ? e.sub_supply_desc : ""].filter(Boolean).join(" · "))}
            {row("Value", `${inrFull(inv.total)} (taxable ${inrFull(inv.subtotal)})`)}
            {row("Transport", [e.trans_mode, e.distance_km ? `${e.distance_km} km` : "", e.vehicle_no, e.vehicle_type === "ODC" ? "ODC" : ""].filter(Boolean).join(" · "))}
            {row("Transporter", [e.transporter_name, e.transporter_id].filter(Boolean).join(" · "))}
            {row("LR / RR / AWB", [e.trans_doc_no, e.trans_doc_date && fmtDate(e.trans_doc_date)].filter(Boolean).join(" · "))}
          </tbody>
        </table>
        <div className="text-[10px] text-[var(--ink-3)] mt-8">Printed from MADIO CRM. The e-way bill itself is on ewaybillgst.gov.in.</div>
      </div>
      <div className="no-print fixed bottom-6 right-6 flex gap-2 z-10">
        <button onClick={onClose} className="btn-ghost">Back</button>
        <button onClick={() => window.print()} className="btn-primary"><Printer size={14} />Print</button>
      </div>
    </div>
  );
}
