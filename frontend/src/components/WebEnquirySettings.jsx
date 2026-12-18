import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Copy, RefreshCw, Save } from "lucide-react";
import api, { API, formatApiError } from "@/lib/api";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { fmtDateTime } from "@/lib/format";

// Website enquiries into leads (docs/WEB_ENQUIRIES.md): the address the company website's enquiry forms post to, who
// gets the new leads, and the division when the form doesn't say. Admin only (Business Settings).
export const fullAddress = (path) => {
  if (!path) return "";
  const base = API.startsWith("http") ? API.replace(/\/api$/, "") : (typeof window !== "undefined" ? window.location.origin : "");
  return `${base}${path}`;
};

const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]";
const label = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";

export default function WebEnquirySettings() {
  const { divisions } = useTenantConfig();
  const [s, setS] = useState(null);
  const [staff, setStaff] = useState([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api.get("/web-enquiries/settings", { skipCache: true }).then(({ data }) => setS(data)).catch(() => setS(null));
    api.get("/users/directory").then(({ data }) => setStaff((data || []).filter((u) => u.active !== false)))
      .catch(() => setStaff([]));
  }, []);
  if (!s) return null;
  const set = (k, v) => setS((x) => ({ ...x, [k]: v }));

  const save = async (extra = {}) => {
    if (saving) return;
    setSaving(true);
    try {
      const { data } = await api.put("/web-enquiries/settings", {
        enabled: s.enabled, assign_to: s.assign_to, default_division: s.default_division, ...extra });
      setS(data);
      toast.success(extra.new_key ? "New address made; update the website with it" : "Website enquiries saved");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setSaving(false); }
  };
  const address = fullAddress(s.path);
  const copy = async () => {
    try { await navigator.clipboard.writeText(address); toast.success("Address copied"); }
    catch { toast.error("Couldn't copy; select the address and copy it"); }
  };

  return (
    <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5 space-y-4" data-testid="web-enquiry-settings">
      <div>
        <div className="font-heading font-semibold text-sm">Website enquiries</div>
        <p className="text-xs text-[var(--ink-3)] mt-1">
          Enquiry forms on the company website can post to the address below. Each one becomes a lead with Source
          Website, or a note on the open lead already on that number, so nothing is typed in twice.
        </p>
      </div>
      <label className="flex items-center gap-2 text-sm cursor-pointer">
        <input type="checkbox" checked={!!s.enabled} onChange={(e) => set("enabled", e.target.checked)}
               className="accent-[var(--brand)]" data-testid="web-enquiry-enabled" />
        Take enquiries from the website
      </label>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <label className={label}>New leads go to</label>
          <select value={s.assign_to || ""} onChange={(e) => set("assign_to", e.target.value)} className={input}
                  data-testid="web-enquiry-assign">
            <option value="">Nobody yet (assign by hand)</option>
            {staff.map((u) => <option key={u.id} value={u.name}>{u.name}</option>)}
          </select>
        </div>
        <div>
          <label className={label}>Division when the form doesn't say</label>
          <select value={s.default_division || ""} onChange={(e) => set("default_division", e.target.value)}
                  className={input} data-testid="web-enquiry-division">
            <option value="">No division</option>
            {(divisions || []).map((d) => <option key={d.id} value={d.slug}>{d.name || d.slug}</option>)}
          </select>
        </div>
      </div>
      {address && (
        <div>
          <label className={label}>Address for the website's forms (keep it private)</label>
          <div className="flex gap-2">
            <input readOnly value={address} className={`${input} font-mono text-xs`} data-testid="web-enquiry-address"
                   onFocus={(e) => e.target.select()} />
            <button type="button" onClick={copy} className="px-3 rounded-lg border border-[var(--border)]" aria-label="Copy address">
              <Copy size={14} />
            </button>
          </div>
          <p className="text-xs text-[var(--ink-3)] mt-1">
            {s.received ? `${s.received} received, last ${fmtDateTime(s.last_at)}.` : "Nothing received yet."}
          </p>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button onClick={() => save()} disabled={saving} className="btn-primary disabled:opacity-60" data-testid="web-enquiry-save">
          <Save size={14} /> {saving ? "Saving…" : "Save"}
        </button>
        {address && (
          <button type="button" onClick={() => save({ new_key: true })} disabled={saving}
                  className="inline-flex items-center gap-1 text-sm text-[var(--brand)] hover:underline disabled:opacity-60"
                  data-testid="web-enquiry-new-key" title="The old address stops working at once">
            <RefreshCw size={13} /> Make a new address
          </button>
        )}
      </div>
    </div>
  );
}
