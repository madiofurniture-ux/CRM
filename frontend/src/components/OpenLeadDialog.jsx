import { useCallback, useRef, useState } from "react";
import Dialog from "@/components/ui/Dialog";

/**
 * One customer can have many leads (a second room, another division, a new home: docs/MULTIPLE_LEADS.md). Saving a
 * lead on a number that already has an OPEN lead in the same division gets a 409 `open_lead_exists` from the server,
 * a Salesforce-style duplicate alert. Wrap the save:
 *
 *   const [withOpenLeadCheck, openLeadDialog] = useOpenLeadCheck(navigate);   // navigate: optional, opens a lead in-app
 *   const res = await withOpenLeadCheck((extra) => api.post("/leads", { ...payload, ...extra }));
 *   if (!res) return;           // the person kept the existing lead: nothing was saved
 *   ...
 *   return <>{page}{openLeadDialog}</>;
 *
 * "Save as a new enquiry" sends the save again with `{confirm_new_lead: true}`. Any other error is thrown as usual.
 */
export const isOpenLeadError = (e) => e?.response?.status === 409 && e?.response?.data?.detail?.code === "open_lead_exists";

export function useOpenLeadCheck(navigate) {
  const [ask, setAsk] = useState(null);           // {message, leads}
  const pending = useRef(null);

  const finish = (answer) => {
    const resolve = pending.current;
    pending.current = null;
    setAsk(null);
    resolve?.(answer);
  };

  const withOpenLeadCheck = useCallback(async (save) => {
    try {
      return await save({});
    } catch (e) {
      if (!isOpenLeadError(e)) throw e;
      const detail = e.response.data.detail;
      const go = await new Promise((resolve) => { pending.current = resolve; setAsk(detail); });
      if (!go) return null;
      return await save({ confirm_new_lead: true });
    }
  }, []);

  const dialog = ask && (
    <Dialog title="This customer already has an open lead" onClose={() => finish(false)} size="md"
            footer={<>
              <button type="button" className="btn-ghost" onClick={() => finish(false)} data-testid="open-lead-cancel">Cancel</button>
              <button type="button" className="btn-primary" onClick={() => finish(true)} data-testid="open-lead-confirm">
                Save as a new enquiry
              </button>
            </>}>
      <div className="space-y-3 text-sm" data-testid="open-lead-dialog">
        <p>{ask.message}</p>
        {(ask.leads || []).length > 0 && <ul className="divide-y divide-[var(--color-border)] rounded border border-[var(--color-border)]">
          {(ask.leads || []).map((l) => (
            <li key={l.id} className="flex items-center justify-between gap-2 px-3 py-2">
              <div className="min-w-0">
                <div className="font-medium truncate">{l.name || "Lead"}</div>
                <div className="text-xs text-[var(--color-text-muted)]">
                  {[l.stage || "New", (l.divisions || []).join(", ") || l.division, l.assigned_to, l.date].filter(Boolean).join(" · ")}
                </div>
              </div>
              <a href={`/leads/${l.id}`} className="text-[var(--color-primary)] hover:underline whitespace-nowrap"
                 onClick={(e) => { finish(false); if (navigate) { e.preventDefault(); navigate(`/leads/${l.id}`); } }}
                 data-testid={`open-lead-${l.id}`}>Open lead →</a>
            </li>
          ))}
        </ul>}
        <p className="text-[var(--color-text-muted)]">
          Same enquiry? Open the lead above and add to it. A new requirement (another room, another site, a later
          purchase) is its own lead, with its own quotation, order and payments, under the same customer.
        </p>
      </div>
    </Dialog>
  );

  return [withOpenLeadCheck, dialog];
}
