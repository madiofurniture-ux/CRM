import { useEffect, useState } from "react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

/** Master Data → Feature Flags: per-tenant switches for things one brand
 * (MADIO / Lucent, same codebase, separate data) wants and the other
 * doesn't — yet. Toggling one here is a business decision, not a deploy. */
export default function FeatureFlagsManager() {
  const [flags, setFlags] = useState(null);
  const [savingKey, setSavingKey] = useState("");

  useEffect(() => { api.get("/feature-flags").then(({ data }) => setFlags(data)); }, []);

  const toggle = async (key, enabled) => {
    setSavingKey(key);
    try {
      const { data } = await api.put(`/feature-flags/${key}`, { enabled });
      setFlags((prev) => ({ ...prev, [key]: data }));
      toast.success(`${data.label} ${enabled ? "turned on" : "turned off"}`);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save the flag");
    } finally {
      setSavingKey("");
    }
  };

  if (!flags) return <div className="text-sm text-[var(--ink-3)]">Loading feature flags…</div>;
  const entries = Object.entries(flags);

  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 space-y-2" data-testid="feature-flags-manager">
      <div>
        <h3 className="font-heading font-semibold">Feature Flags</h3>
        <p className="text-xs text-[var(--ink-3)]">
          Things built once in the shared codebase, switched on per tenant. Off here means off for this company only — the other tenant keeps its own setting.
        </p>
      </div>
      {!entries.length && <p className="text-xs text-[var(--ink-3)]">No feature flags registered yet.</p>}
      <div className="divide-y divide-[var(--border-light)]">
        {entries.map(([key, f]) => (
          <label key={key} className="flex items-start gap-3 py-2.5 cursor-pointer" data-testid={`feature-flag-${key}`}>
            <input
              type="checkbox"
              checked={f.enabled}
              disabled={savingKey === key}
              onChange={(e) => toggle(key, e.target.checked)}
              className="accent-[var(--brand)] mt-0.5"
            />
            <span className="flex-1">
              <span className="block text-sm font-medium">{f.label}</span>
              {f.description && <span className="block text-xs text-[var(--ink-3)]">{f.description}</span>}
            </span>
          </label>
        ))}
      </div>
    </section>
  );
}
