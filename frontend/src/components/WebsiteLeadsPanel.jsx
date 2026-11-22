import { useCallback, useEffect, useState } from "react";
import { Copy, Globe, KeyRound, RefreshCw } from "lucide-react";
import api, { formatApiError } from "@/lib/api";
import { fmtRelativeDateTime } from "@/lib/format";
import { toast } from "sonner";

/** Business Settings → Website leads: the key the company's website uses to post enquiries into Leads, and the
 * latest enquiries it sent. Admin only (the routes refuse anyone else). docs/WEBSITE_LEADS.md */
export default function WebsiteLeadsPanel() {
  const [status, setStatus] = useState(null);
  const [newKey, setNewKey] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.get("/leads/website-key", { skipCache: true }).then(({ data }) => setStatus(data)).catch(() => setStatus(null));
  }, []);
  useEffect(() => { load(); }, [load]);

  const generate = async () => {
    if (status?.key && !window.confirm("Generate a new key? The website stops sending leads until its CRM_LEAD_KEY setting gets the new key.")) return;
    setBusy(true);
    try { const { data } = await api.post("/leads/website-key"); setNewKey(data.key); load(); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't generate a key"); }
    finally { setBusy(false); }
  };

  const revoke = async () => {
    if (!window.confirm("Stop the website key? Website enquiries will no longer reach Leads (the website keeps its backup copy).")) return;
    setBusy(true);
    try { await api.delete("/leads/website-key"); setNewKey(""); load(); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't stop the key"); }
    finally { setBusy(false); }
  };

  const copy = () => navigator.clipboard?.writeText(newKey).then(() => toast.success("Key copied"));

  return (
    <section className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5 space-y-3" data-testid="website-leads-panel">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="font-heading font-semibold text-sm flex items-center gap-2"><Globe size={14} /> Website leads</div>
          <p className="text-xs text-[var(--ink-3)] max-w-xl mt-1">
            Enquiries from your website's forms arrive in Leads with source "Website". A number that already has an open
            lead in the same division gets a note on that lead instead of a new one.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-ghost text-sm" onClick={load}><RefreshCw size={13} /> Check</button>
          {status?.key && <button type="button" className="btn-ghost text-sm disabled:opacity-60" onClick={revoke} disabled={busy}>Stop key</button>}
          <button type="button" className={`${status?.key ? "btn-ghost" : "btn-primary"} text-sm disabled:opacity-60`} onClick={generate} disabled={busy}
                  data-testid="website-key-generate">
            <KeyRound size={13} /> {status?.key ? "New key" : "Generate key"}
          </button>
        </div>
      </div>

      <div className="text-xs text-[var(--ink-2)]">
        {status?.key
          ? <>Key <span className="font-mono">{status.key.prefix}…</span> is active. Last used: {status.key.last_used_at ? fmtRelativeDateTime(status.key.last_used_at) : "not yet"}.</>
          : "No key yet: the website can't send leads until you generate one."}
      </div>

      {newKey && (
        <div className="p-3 rounded-lg border border-amber-200 bg-amber-50 text-sm space-y-2" data-testid="website-key-new">
          <div className="text-xs text-amber-900">
            Copy this key now; it is not shown again. Put it in the website's hosting settings (Vercel → Settings →
            Environment Variables) as <span className="font-mono">CRM_LEAD_KEY</span>, then redeploy the website.
          </div>
          <div className="flex items-center gap-2">
            <input readOnly value={newKey} className="flex-1 px-2 py-1.5 text-xs font-mono rounded-lg border border-[var(--border)] bg-white" onFocus={(e) => e.target.select()} />
            <button type="button" className="btn-ghost text-sm" onClick={copy}><Copy size={13} /> Copy</button>
          </div>
        </div>
      )}

      {status?.recent?.length > 0 && (
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">Latest website enquiries</div>
          <ul className="divide-y divide-[var(--border)] text-xs">
            {status.recent.map((r) => (
              <li key={r.id} className="py-1.5 flex flex-wrap gap-x-3 justify-between">
                <a className="text-[var(--brand)] hover:underline" href={`/leads/${r.lead_id}`}>{r.name}</a>
                <span className="text-[var(--ink-3)]">
                  {[r.division, r.form, r.campaign, r.created ? "new lead" : "note on open lead"].filter(Boolean).join(" · ")} · {fmtRelativeDateTime(r.at)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
