import { useState } from "react";
import { toast } from "sonner";
import Dialog from "@/components/ui/Dialog";
import PicklistSelect from "@/components/PicklistSelect";
import api from "@/lib/api";

/** Change a customer into an architect (Salesforce "Change record type", docs/CONTACTS.md "Customer → architect"):
 *  the person gets an architect record (or the one already under their number) and their contact card the Architect
 *  role; the customer record and every lead, quotation and sale on it stay as they are, and the change is written on
 *  their timelines. POST /customers/{id}/change-to-architect, or `endpoint` (the Contact card's own route). */
export default function ChangeToArchitectDialog({ customer, endpoint, onClose, onDone }) {
  const [form, setForm] = useState({ type: "Architect", firm: customer.company || "", location: "", note: "" });
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v?.target ? v.target.value : v }));
  const input = "w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";

  const save = async () => {
    setBusy(true);
    try {
      const { data } = await api.post(endpoint || `/customers/${customer.public_id || customer.id}/change-to-architect`, form);
      toast.success(data.created ? `${customer.name} is now an architect` : `${customer.name} linked to their architect record`);
      onDone?.(data);
    } catch (e) {
      const d = e?.response?.data?.detail;
      toast.error(typeof d === "string" ? d : d?.message || "Couldn't change this customer");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog title="Change to architect" onClose={onClose}
            footer={<>
              <button type="button" className="px-3 py-2 rounded-lg border border-[var(--color-border)] text-sm" onClick={onClose}>Cancel</button>
              <button type="button" className="px-3 py-2 rounded-lg bg-[var(--color-primary)] text-white text-sm disabled:opacity-60"
                      disabled={busy} onClick={save} data-testid="cta-save">{busy ? "Changing…" : "Change to architect"}</button>
            </>}>
      <div className="space-y-3 text-sm" data-testid="change-to-architect">
        <p className="text-[var(--color-text-muted)]">
          <b className="text-[var(--color-text)]">{customer.name}</b> becomes an architect, with the same contact card.
          Their leads, quotations, orders and payments stay linked as they are, and the change is written on their timelines.
        </p>
        <label className="block">
          <span className="text-xs text-[var(--color-text-muted)]">Type</span>
          <PicklistSelect list="architect_types" value={form.type} onChange={set("type")} required className={input} testId="cta-type" />
        </label>
        <label className="block">
          <span className="text-xs text-[var(--color-text-muted)]">Firm</span>
          <input className={input} value={form.firm} onChange={set("firm")} data-testid="cta-firm" />
        </label>
        <label className="block">
          <span className="text-xs text-[var(--color-text-muted)]">Location</span>
          <input className={input} value={form.location} onChange={set("location")} data-testid="cta-location" />
        </label>
        <label className="block">
          <span className="text-xs text-[var(--color-text-muted)]">Why (optional, shown on the timeline)</span>
          <input className={input} value={form.note} onChange={set("note")} placeholder="Was saved as a customer by mistake" data-testid="cta-note" />
        </label>
      </div>
    </Dialog>
  );
}
