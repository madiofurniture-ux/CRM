import { useState } from "react";
import { Link } from "react-router-dom";
import Dialog from "@/components/ui/Dialog";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import api, { formatApiError } from "@/lib/api";
import { toast } from "sonner";

/**
 * Copy a quotation (Salesforce "Clone with related", Dynamics 365 "Copy quote"): a new quotation with its own number,
 * today's date and the division's validity, starting from this one's current lines and pricing, prepared by whoever
 * copies it. For the same customer by default, or for another customer picked here. POST /quotes/{id}/copy; the server
 * checks stock and keeps landing prices hidden (docs/QUOTATIONS.md "Copying a quotation").
 * `onCopied(quote)` gets the new quotation.
 */
export default function CopyQuoteDialog({ quote, onClose, onCopied }) {
  const [forWhom, setForWhom] = useState("same");          // "same" | "other"
  const [customer, setCustomer] = useState(null);
  const [busy, setBusy] = useState(false);
  const other = forWhom === "other";
  const ready = !busy && (!other || !!customer?.id);

  const copy = async () => {
    if (!ready) return;
    setBusy(true);
    try {
      const body = other ? { customer_id: customer.id } : {};
      const { data } = await api.post(`/quotes/${quote.id}/copy`, body);
      toast.success(data?.quote_no ? `New quotation ${data.quote_no} is ready` : "New quotation is ready");
      onCopied?.(data);
      onClose?.();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't copy the quotation");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog title="Copy quotation" onClose={onClose} size="md"
            footer={<>
              <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
              <button type="button" className="btn-primary" disabled={!ready} onClick={copy}
                      data-testid="quote-copy-save">{busy ? "Copying…" : "Make the copy"}</button>
            </>}>
      <div className="space-y-3 text-sm" data-testid="quote-copy-dialog">
        <fieldset className="space-y-1.5">
          <legend className="text-xs font-semibold text-[var(--color-text-muted)] mb-1">Who is the new quotation for?</legend>
          <label className="flex items-center gap-2">
            <input type="radio" name="copy-for" checked={!other} onChange={() => setForWhom("same")}
                   data-testid="quote-copy-same" />
            Same customer{quote?.customer ? ` (${quote.customer})` : ""}
          </label>
          <label className="flex items-center gap-2">
            <input type="radio" name="copy-for" checked={other} onChange={() => setForWhom("other")}
                   data-testid="quote-copy-other" />
            Another customer
          </label>
        </fieldset>
        {other && (
          <CustomerProjectPicker customerId={customer?.id || ""} withProject={false} allowNewProject={false}
                                 division={quote?.division} compact testid="quote-copy-customer"
                                 onChange={({ customer: c }) => setCustomer(c || null)} />
        )}
        <div className="rounded-md bg-[var(--color-surface-2,#f6f6f4)] p-2.5 text-xs text-[var(--color-text-muted)] space-y-1">
          <p><span className="font-semibold">Carried over:</span> the lines with their pictures and specs, discounts,
            GST rate, transport, terms and the print layout.</p>
          <p><span className="font-semibold">Starts fresh:</span> a new number, today's date and validity, version 1,
            prepared by you, and approval checked again. No order, payments, follow-ups or files come across.</p>
          {other && <p>For another customer the referral, lead and project are left off, and GST follows their card.</p>}
        </div>
      </div>
    </Dialog>
  );
}

/** The quotation this one was copied from: a link when the person may open it, else just its number. */
export function CopiedFrom({ from }) {
  if (!from?.quote_no) return "";
  return (
    <span data-testid="quote-copied-from">
      {from.id
        ? <Link to={`/quotes/${from.id}`} className="text-[var(--color-primary)] hover:underline">{from.quote_no}</Link>
        : from.quote_no}
      {from.customer ? ` (${from.customer})` : ""}
    </span>
  );
}
