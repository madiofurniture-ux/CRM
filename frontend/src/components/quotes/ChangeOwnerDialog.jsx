import { useState } from "react";
import Dialog from "@/components/ui/Dialog";
import StaffPicker from "@/components/StaffPicker";
import api, { formatApiError } from "@/lib/api";
import { toast } from "sonner";

/**
 * Salesforce "Change Owner" for a quotation: pick a team member as "Prepared by" (`by_user`, printed on the PDF and
 * used by dashboards and own / team scope). Saved with PUT /quotes/{id}; the server checks the name is one of the
 * company's active staff and records the change in the quotation's history (docs/QUOTATIONS.md "Changing Prepared by").
 * `onSaved(quote)` gets the saved quotation.
 */
export default function ChangeOwnerDialog({ quote, onClose, onSaved }) {
  const [owner, setOwner] = useState(quote?.by_user || "");
  const [busy, setBusy] = useState(false);
  const changed = owner.trim() && owner.trim() !== (quote?.by_user || "").trim();

  const save = async () => {
    if (!changed || busy) return;
    setBusy(true);
    try {
      const { data } = await api.put(`/quotes/${quote.id}`, { by_user: owner.trim() });
      toast.success(`Prepared by is now ${owner.trim()}`);
      onSaved?.(data);
      onClose?.();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't change Prepared by");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog title="Change owner" onClose={onClose} size="sm"
            footer={<>
              <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
              <button type="button" className="btn-primary" disabled={!changed || busy} onClick={save}
                      data-testid="quote-owner-save">{busy ? "Saving…" : "Save"}</button>
            </>}>
      <div className="space-y-2 text-sm" data-testid="quote-owner-dialog">
        <label className="block text-xs font-semibold text-[var(--color-text-muted)]">Prepared by</label>
        <StaffPicker value={owner} onChange={(name) => setOwner(name || "")} testId="quote-owner-picker" />
        <p className="text-xs text-[var(--color-text-muted)]">
          Printed on the quotation as “Prepared by”. The new owner sees it in their quotations and follow-ups.
        </p>
      </div>
    </Dialog>
  );
}
