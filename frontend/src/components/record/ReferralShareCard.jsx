import { useCallback, useEffect, useState } from "react";
import { Handshake, Lock } from "lucide-react";
import { toast } from "sonner";
import { RelatedCard } from "@/components/record/RecordPage";
import ArchitectPicker from "@/components/ArchitectPicker";
import api, { formatApiError } from "@/lib/api";
import { fmtDateTime, inrFull } from "@/lib/format";

/** The share of a sale that goes to the architect or interior designer who referred the customer
 * (GET/PUT /sales/{id}/referral and /quotes/{id}/referral, docs/REFERRAL_SHARE.md). The share is on the value before
 * GST and becomes the architect's payout on Incentives. Only people with the Incentives grant see this card, because
 * the share tells you the margin. */
export default function ReferralShareCard({ entity = "sale", id, refreshKey, testid = "referral-share" }) {
  const base = entity === "quote" ? `/quotes/${id}/referral` : `/sales/${id}/referral`;
  const [view, setView] = useState(null);
  const [editing, setEditing] = useState(false);
  const [pct, setPct] = useState("");
  const [architect, setArchitect] = useState(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => api.get(base, { skipCache: true })
    .then(({ data }) => setView(data)).catch(() => setView(null)), [base]);
  useEffect(() => { load(); }, [load, refreshKey]);

  if (!view) return null;
  const hasShare = Number(view.pct) > 0;
  const startEdit = () => {
    setPct(view.pct != null ? String(view.pct) : "10");
    setArchitect(view.architect_id ? { id: view.architect_id, name: view.architect_name } : null);
    setEditing(true);
  };
  const preview = Math.round((Number(view.base) || 0) * (Number(pct) || 0)) / 100;

  const save = async (nextPct) => {
    if (saving) return;
    const n = nextPct === undefined ? (pct === "" ? null : Number(pct)) : nextPct;
    if (n != null && (Number.isNaN(n) || n < 0 || n > 30)) { toast.error("The share has to be between 0% and 30%"); return; }
    if (n && !architect?.id && !view.architect_id) { toast.error("Pick who referred this customer first"); return; }
    setSaving(true);
    try {
      const body = { pct: n };
      if (architect?.id && architect.id !== view.architect_id) body.architect_id = architect.id;
      const { data } = await api.put(base, body);
      setView(data);
      setEditing(false);
      toast.success(n ? "Referral share saved" : "Referral share removed");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save the referral share"); }
    finally { setSaving(false); }
  };

  const Row = ({ label, value, id: rid, strong }) => (
    <div className="flex items-baseline justify-between gap-2 py-0.5 text-sm" data-testid={`${testid}-${rid}`}>
      <span className="text-[var(--color-text-muted)]">{label}</span>
      <span className={`font-mono ${strong ? "font-semibold" : ""}`}>{value}</span>
    </div>
  );

  return (
    <RelatedCard title="Referral share" icon={Handshake} testid={testid}>
      {!editing ? (
        <div className="py-1">
          {view.architect_name
            ? <p className="text-sm font-medium pb-1">{view.architect_name}{view.architect_type ? <span className="text-xs text-[var(--color-text-muted)]"> · {view.architect_type}</span> : null}</p>
            : <p className="text-xs text-[var(--color-text-muted)] pb-1">No architect or interior designer on this {entity === "quote" ? "quotation" : "order"}.</p>}
          {hasShare ? (
            <>
              <Row label={`Share at ${view.pct}% of ${inrFull(view.base)} ${view.base_kind === "with_gst" ? "with GST" : "before GST"}`} value={inrFull(view.share)} id="share" strong />
              {view.payout && <>
                <Row label={`Due so far (${inrFull(view.collected)} collected)`} value={inrFull(view.due_so_far)} id="due" />
                <Row label="Paid out" value={inrFull(view.paid_out)} id="paid" />
                <Row label="Payable now" value={inrFull(view.payable_now)} id="payable" strong />
                <p className="text-[11px] text-[var(--color-text-muted)] pt-1" data-testid={`${testid}-status`}>
                  Payout {view.payout.status}{view.locked ? " · approved, so the share can't change here" : ""}. Track it on Incentives → Referral shares.
                </p>
              </>}
              {entity === "quote" && !view.converted && (
                <p className="text-[11px] text-[var(--color-text-muted)] pt-1">Becomes the architect's payout when the quotation is converted to a sale.</p>
              )}
            </>
          ) : <p className="text-xs text-[var(--color-text-muted)]">No referral share set.</p>}
          {view.set_by && <p className="text-[11px] text-[var(--color-text-muted)] pt-1">Set by {view.set_by}{view.set_at ? `, ${fmtDateTime(view.set_at)}` : ""}.</p>}
          {view.can_edit && (
            <div className="pt-2 flex gap-2">
              {view.locked
                ? <span className="inline-flex items-center gap-1 text-xs text-[var(--color-text-muted)]"><Lock size={12} /> Approved payouts are changed on Incentives</span>
                : <>
                    <button type="button" className="lx-btn" onClick={startEdit} data-testid={`${testid}-edit`}>{hasShare ? "Change share" : "Set share"}</button>
                    {hasShare && <button type="button" className="lx-btn" disabled={saving} onClick={() => save(0)} data-testid={`${testid}-clear`}>Remove</button>}
                  </>}
            </div>
          )}
        </div>
      ) : (
        <div className="py-1 space-y-2">
          <label className="block text-xs font-semibold">Referred by (architect or interior designer)</label>
          <ArchitectPicker id={architect?.id || ""} name={architect?.name || ""} testId={`${testid}-architect`}
            onChange={(a) => setArchitect(a && a.id ? { id: a.id, name: a.name } : null)} />
          <label className="block text-xs font-semibold">Share (%)</label>
          <input type="number" min="0" max="30" step="0.5" value={pct} onChange={(e) => setPct(e.target.value)} data-testid={`${testid}-pct`}
            className="w-full px-3 py-2 text-sm rounded-lg border border-[var(--border)] outline-none focus:border-[var(--brand)] font-mono" />
          <p className="text-xs text-[var(--color-text-muted)]">{inrFull(preview)} on {inrFull(view.base)} before GST.</p>
          <div className="flex gap-2 pt-1">
            <button type="button" className="lx-btn lx-btn-brand" disabled={saving} onClick={() => save()} data-testid={`${testid}-save`}>{saving ? "Saving…" : "Save share"}</button>
            <button type="button" className="lx-btn" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </div>
      )}
    </RelatedCard>
  );
}
