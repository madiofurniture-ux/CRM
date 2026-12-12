import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Download, Printer, X } from "lucide-react";
import api, { formatApiError } from "@/lib/api";
import { inrFull, fmtDate } from "@/lib/format";
import { GST_STATES } from "@/lib/gstPlaces";

/** E-way bill for one issued tax invoice (docs/EWAY_BILL.md). Part A comes from the invoice and Master Data → Company
 * & GST; Part B (transport) is typed here. "Download NIC JSON" gives the file for bulk upload at ewaybillgst.gov.in;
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
const SUB_TYPES = ["Supply", "Job Work", "Sales Return", "Exhibition or Fairs", "For Own Use", "Others"];
const STEPS = ["Draft", "JSON Exported", "Generated"];

export default function EWayBillDialog({ invoice, onClose, onChanged }) {
  const [view, setView] = useState(null);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState("");
  const [ewbNo, setEwbNo] = useState("");
  const [ewbAt, setEwbAt] = useState("");
  const [printing, setPrinting] = useState(false);

  const take = (data) => {
    setView(data);
    const e = data.eway_bill;
    setForm({ ...e, ship_to: { ...(e.ship_to || {}) } });
  };
  useEffect(() => {
    api.get(`/invoices/${invoice.id}/eway-bill`, { skipCache: true }).then(({ data }) => take(data))
      .catch((e) => { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't open the e-way bill"); onClose(); });
  }, [invoice.id]);  // eslint-disable-line react-hooks/exhaustive-deps

  if (!view || !form) return null;
  const ewb = view.eway_bill;
  const generated = ewb.status === "Generated";
  const cancelled = ewb.status === "Cancelled";
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const setShip = (k, v) => setForm((f) => ({ ...f, ship_to: { ...f.ship_to, [k]: v } }));
  const inv = view.invoice;
  const place = (view.places || []).find((p) => p.id === form.dispatch_place_id);

  const body = () => {
    const b = { trans_mode: form.trans_mode, distance_km: Number(form.distance_km) || 0, transporter_name: form.transporter_name || "",
      transporter_id: form.transporter_id || "", vehicle_no: form.vehicle_no || "", vehicle_type: form.vehicle_type || "Regular",
      trans_doc_no: form.trans_doc_no || "", trans_doc_date: form.trans_doc_date || "" };
    if (!generated) Object.assign(b, { dispatch_place_id: form.dispatch_place_id || null, ship_to: form.ship_to,
      sub_supply_type: form.sub_supply_type, doc_type: form.doc_type, supply_type: form.supply_type });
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
    const { data } = await api.put(`/invoices/${invoice.id}/eway-bill`, body());
    take(data);
    toast.success(data.errors.length ? "Saved. A few details are still missing." : "Saved");
  });
  const download = () => call("json", async () => {
    const { data: saved } = await api.put(`/invoices/${invoice.id}/eway-bill`, body());
    take(saved);
    const { data } = await api.post(`/invoices/${invoice.id}/eway-bill/export`);
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `EWB-${String(inv.invoice_no || "invoice").replace(/[^A-Za-z0-9-]+/g, "-")}.json`;
    a.click();
    URL.revokeObjectURL(url);
    const { data: fresh } = await api.get(`/invoices/${invoice.id}/eway-bill`, { skipCache: true });
    take(fresh);
    toast.success("File downloaded. Upload it at ewaybillgst.gov.in (Generate → Bulk), then type the number here.");
  });
  const markGenerated = () => call("gen", async () => {
    const at = ewbAt ? new Date(ewbAt).toISOString() : "";
    const { data } = await api.post(`/invoices/${invoice.id}/eway-bill/generated`, { ewb_no: ewbNo, ewb_date: at });
    take(data);
    toast.success(`E-way bill ${data.eway_bill.ewb_no} recorded`);
  });
  const cancel = () => {
    const reason = window.prompt("Cancelled on the portal? Say why (for example: order cancelled, data entry mistake).");
    if (!reason) return;
    call("cancel", async () => {
      const { data } = await api.post(`/invoices/${invoice.id}/eway-bill/cancel`, { reason });
      take(data);
      toast.success("E-way bill marked cancelled");
    });
  };

  if (printing) return <EWaySlip view={view} onClose={() => setPrinting(false)} />;

  const field = "w-full px-2.5 py-1.5 rounded-md border border-[var(--border)] bg-white text-sm disabled:bg-[var(--surface-2)]";
  const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
  const req = view.requirement;
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-2 md:p-4" onClick={onClose}>
      <div className="bg-white rounded-xl border w-full max-w-3xl max-h-[95vh] flex flex-col" onClick={(e) => e.stopPropagation()} data-testid="eway-dialog">
        <div className="flex items-center justify-between px-5 py-4 border-b">
          <div>
            <h3 className="font-heading font-semibold text-lg">E-way bill · {inv.invoice_no}</h3>
            <div className="text-xs text-[var(--ink-3)]">{inv.customer} · {inrFull(inv.total)} · {fmtDate(inv.date)}</div>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]" aria-label="Close"><X size={16} /></button>
        </div>
        <div className="p-5 overflow-y-auto space-y-5">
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
            <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm" data-testid="eway-generated">
              E-way bill <b className="font-mono">{ewb.ewb_no}</b>, valid until <b>{new Date(ewb.valid_until).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })}</b>.
              Only the transport can change now; change the vehicle on the portal too.
            </div>
          )}

          <section className="space-y-3">
            <div className="text-sm font-semibold">Part A · from the invoice</div>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-3 text-sm">
              <Info l="Supplier GSTIN" v={view.company.gstin || "Not set in Master Data"} warn={!view.company.gstin} />
              <Info l="Recipient GSTIN" v={inv.gstin || "URP (unregistered)"} />
              <Info l="Place of supply" v={inv.place_of_supply} />
              <Info l="Document" v={`${form.doc_type} ${inv.invoice_no} · ${fmtDate(inv.date)}`} />
              <Info l="Taxable value" v={inrFull(inv.subtotal)} />
              <Info l={inv.is_igst ? "IGST" : "CGST + SGST"} v={inrFull(inv.is_igst ? inv.igst : (inv.cgst || 0) + (inv.sgst || 0))} />
            </div>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
              <label className={lbl}>Supply type
                <select className={field} value={form.supply_type} disabled={generated || cancelled} onChange={(e) => set("supply_type", e.target.value)}>
                  <option>Outward</option><option>Inward</option>
                </select>
              </label>
              <label className={lbl}>Sub-type
                <select className={field} value={form.sub_supply_type} disabled={generated || cancelled} onChange={(e) => set("sub_supply_type", e.target.value)}>
                  {SUB_TYPES.map((s) => <option key={s}>{s}</option>)}
                </select>
              </label>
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
            <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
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
            <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
              <label className={lbl}>Mode
                <select className={field} value={form.trans_mode} disabled={cancelled} onChange={(e) => set("trans_mode", e.target.value)}>
                  {MODES.map((m) => <option key={m}>{m}</option>)}
                </select>
              </label>
              <label className={lbl}>Distance (km)
                <input type="number" min="1" max="4000" className={field} value={form.distance_km || ""} disabled={cancelled}
                       onChange={(e) => set("distance_km", e.target.value)} data-testid="eway-distance" />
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
        </div>
        <div className="px-5 py-4 border-t flex flex-wrap justify-end gap-2">
          {(generated || ewb.status === "JSON Exported") && <button className="btn-ghost text-sm text-[var(--danger)]" disabled={!!busy} onClick={cancel}>Mark cancelled</button>}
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
  const inv = view.invoice;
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
