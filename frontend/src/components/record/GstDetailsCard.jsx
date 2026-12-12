import { useState } from "react";
import { Link } from "react-router-dom";
import { Landmark, Pencil } from "lucide-react";
import { toast } from "sonner";
import { RelatedCard } from "@/components/record/RecordPage";
import api, { formatApiError } from "@/lib/api";
import { inrFull } from "@/lib/format";
import { ALWAYS_IGST, GST_TYPES, NEEDS_GSTIN, STATES, checkGstForm, cleanGstin, gstSplit, gstinProblem, stateCode, stateOfGstin } from "@/lib/gst";

const inputCls = "w-full px-2 py-1.5 text-sm rounded-lg border border-[var(--border)] outline-none focus:border-[var(--brand)] bg-white";

/** GST details of a quotation or sales order (docs/GST_DETAILS.md): GST type, GSTIN, name as per GST, place of supply,
 * and how its GST splits (CGST + SGST, or IGST). As in Dynamics 365's Tax information and Salesforce's tax treatment,
 * the customer card is the default and the details travel quotation → order → invoice. A converted quotation's
 * details are the order's: `lockedTo` names that order. */
export default function GstDetailsCard({ entity, record, taxTotal, canEdit, lockedTo, onSaved, testid = "gst-card" }) {
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  if (!record) return null;
  const path = entity === "sale" ? `/sales/${record.id}` : `/quotes/${record.id}`;
  const has = !!(record.gstin || record.place_of_supply || (record.gst_type && record.gst_type !== "Unregistered"));
  const split = gstSplit(taxTotal, !!record.is_igst);

  const open = () => {
    setForm({ gst_type: record.gst_type || (record.gstin ? "Registered" : "Unregistered"), gstin: record.gstin || "",
              gst_legal_name: record.gst_legal_name || "", place_of_supply: record.place_of_supply || "" });
    setEditing(true);
  };
  const set = (k, v) => setForm((f) => {
    const next = { ...f, [k]: v };
    if (k === "gstin") {
      // The place of supply starts as the GSTIN's state (it can still be changed: billed here, delivered there).
      const fromGstin = stateOfGstin(v);
      if (fromGstin && (!f.place_of_supply || f.place_of_supply === stateOfGstin(f.gstin))) next.place_of_supply = fromGstin;
      if (cleanGstin(v) && f.gst_type === "Unregistered") next.gst_type = "Registered";
    }
    if (k === "gst_type" && v === "Unregistered") next.gstin = "";
    if (k === "gst_type" && v === "Export") { next.gstin = ""; next.place_of_supply = "Other Country"; }
    if (k === "gst_type" && v !== "Export" && f.place_of_supply === "Other Country") next.place_of_supply = "";
    return next;
  });
  const checked = form ? checkGstForm(form) : {};
  const save = async () => {
    if (checked.problem || saving) return;
    setSaving(true);
    try {
      await api.put(path, checked.patch);
      toast.success("GST details saved");
      setEditing(false);
      onSaved?.();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't save the GST details");
    } finally { setSaving(false); }
  };

  const action = canEdit && !lockedTo && !editing && (
    <button type="button" className="lx-icon-btn" onClick={open} aria-label="Edit GST details" data-testid={`${testid}-edit`}><Pencil size={13} /></button>
  );

  return (
    <RelatedCard title="GST details" icon={Landmark} action={action} testid={testid}>
      {!editing && (
        <div className="text-sm py-1 space-y-1" data-testid={`${testid}-view`}>
          {has ? (
            <dl className="grid grid-cols-[auto,1fr] gap-x-3 gap-y-1">
              <dt className="text-[var(--color-text-muted)]">GST type</dt><dd>{record.gst_type || "Registered"}</dd>
              <dt className="text-[var(--color-text-muted)]">GSTIN</dt><dd className="font-mono" data-testid={`${testid}-gstin`}>{record.gstin || "—"}</dd>
              {record.gst_legal_name && <><dt className="text-[var(--color-text-muted)]">Name as per GST</dt><dd>{record.gst_legal_name}</dd></>}
              <dt className="text-[var(--color-text-muted)]">Place of supply</dt>
              <dd data-testid={`${testid}-pos`}>{record.place_of_supply ? `${stateCode(record.place_of_supply) ? `${stateCode(record.place_of_supply)}-` : ""}${record.place_of_supply}` : "Home state"}</dd>
            </dl>
          ) : (
            <p className="text-[var(--color-text-muted)]">Unregistered buyer, billed in the home state.{canEdit && !lockedTo ? " Add a GSTIN for a business buyer." : ""}</p>
          )}
          {Number(taxTotal) > 0 && (
            <p className="text-xs text-[var(--color-text-muted)]" data-testid={`${testid}-split`}>
              {record.is_igst ? `IGST ${inrFull(split.igst)}` : `CGST ${inrFull(split.cgst)} + SGST ${inrFull(split.sgst)}`}
            </p>
          )}
          {lockedTo && (
            <p className="text-xs text-[var(--color-text-muted)]">
              This quotation became order <Link to={`/sales/${lockedTo.id}`} className="text-[var(--color-primary)] hover:underline">{lockedTo.sale_no || "Open"}</Link>. Change GST details there.
            </p>
          )}
        </div>
      )}
      {editing && form && (
        <div className="space-y-2 py-1 text-sm" data-testid={`${testid}-form`}>
          <label className="block">
            <span className="text-xs text-[var(--color-text-muted)]">GST type</span>
            <select className={inputCls} value={form.gst_type} onChange={(e) => set("gst_type", e.target.value)} data-testid={`${testid}-type`}>
              {GST_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </label>
          {form.gst_type !== "Unregistered" && form.gst_type !== "Export" && (
            <label className="block">
              <span className="text-xs text-[var(--color-text-muted)]">GSTIN{NEEDS_GSTIN.includes(form.gst_type) ? " *" : ""}</span>
              <input className={`${inputCls} font-mono uppercase`} maxLength={18} value={form.gstin} placeholder="36ABCDE1234F1Z5"
                     onChange={(e) => set("gstin", e.target.value)} data-testid={`${testid}-gstin-input`} />
              {form.gstin && gstinProblem(form.gstin) && <span className="text-xs text-[var(--color-danger)]">{gstinProblem(form.gstin)}</span>}
            </label>
          )}
          {form.gst_type !== "Unregistered" && (
            <label className="block">
              <span className="text-xs text-[var(--color-text-muted)]">Name as per GST (if different)</span>
              <input className={inputCls} maxLength={120} value={form.gst_legal_name} onChange={(e) => set("gst_legal_name", e.target.value)}
                     data-testid={`${testid}-legal`} />
            </label>
          )}
          <label className="block">
            <span className="text-xs text-[var(--color-text-muted)]">Place of supply (where the goods are delivered)</span>
            <select className={inputCls} value={form.place_of_supply} onChange={(e) => set("place_of_supply", e.target.value)} data-testid={`${testid}-pos-input`}>
              {/* Blank means the GSTIN's state when there is a GSTIN (backend gst_details.shape), else the home state. */}
              <option value="">{stateOfGstin(form.gstin) && !gstinProblem(form.gstin) ? `Same as GSTIN (${stateOfGstin(form.gstin)})` : "Home state"}</option>
              {STATES.filter(([, n]) => form.gst_type === "Export" || n !== "Other Country").map(([c, n]) => <option key={c} value={n}>{c}-{n}</option>)}
            </select>
          </label>
          {ALWAYS_IGST.includes(form.gst_type) && <p className="text-xs text-[var(--color-text-muted)]">{form.gst_type} supplies are billed with IGST.</p>}
          {checked.problem && !gstinProblem(form.gstin) && <p className="text-xs text-[var(--color-danger)]" data-testid={`${testid}-problem`}>{checked.problem}</p>}
          <div className="flex justify-end gap-2 pt-1">
            <button type="button" className="lx-btn" onClick={() => setEditing(false)}>Cancel</button>
            <button type="button" className="lx-btn lx-btn-brand" disabled={!!checked.problem || saving} onClick={save} data-testid={`${testid}-save`}>Save</button>
          </div>
        </div>
      )}
    </RelatedCard>
  );
}
