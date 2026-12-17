import { useCallback, useEffect, useState } from "react";
import { Zap } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

/** Ready flows per division (backend flow_packs.py). A pack's flows are saved switched off, each limited to its
 * division, so nothing runs until an admin reads one and turns it on. */
export default function DivisionPacks({ onAdded }) {
  const [packs, setPacks] = useState(null);
  const [busy, setBusy] = useState("");
  const load = useCallback(() => {
    api.get("/flows/packs", { skipCache: true }).then(({ data }) => setPacks(data || []))
      .catch((err) => { setPacks([]); toast.error(formatApiError(err.response?.data?.detail) || "Couldn't load the packs"); });
  }, []);
  useEffect(() => { load(); }, [load]);
  const add = async (p) => {
    setBusy(p.id);
    try {
      const { data } = await api.post(`/flows/packs/${p.id}/install`);
      const n = (data.added || []).length;
      const left = (data.skipped || []).length ? ` Left out, as its stage isn't in your workflow: ${data.skipped.join(", ")}.` : "";
      toast.success(n ? `Added ${n} ${p.division_name} flow${n === 1 ? "" : "s"}, all switched off. Turn on the ones you want.${left}`
                      : `Nothing new to add from the ${p.division_name} pack.${left}`);
      load();
      if (n) onAdded?.();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail) || "Couldn't add the pack"); }
    finally { setBusy(""); }
  };
  if (!packs) return <div className="text-sm text-[var(--color-text-muted)]">Loading packs…</div>;
  return (
    <div className="space-y-3" data-testid="division-packs">
      <p className="text-sm text-[var(--color-text-muted)]">
        Each division sells its own way. A pack adds flows written for one division, switched off and limited to that
        division, so you can read and adjust each one before turning it on.
      </p>
      <ul className="grid gap-3 md:grid-cols-3">
        {packs.map((p) => {
          const left = p.flows.filter((f) => !f.added).length;
          return (
            <li key={p.id} className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 flex flex-col gap-2"
                data-testid={`pack-${p.id}`}>
              <div className="font-semibold">{p.division_name}</div>
              <div className="text-sm text-[var(--color-text-muted)]">{p.summary}</div>
              <ul className="text-sm space-y-1">
                {p.flows.map((f) => (
                  <li key={f.key} className="flex items-start gap-2">
                    <Zap size={13} className="mt-0.5 shrink-0 text-[var(--color-text-muted)]" />
                    <span className="flex-1">{f.name}</span>
                    {f.added && <span className="text-xs text-[var(--color-text-muted)]">Added</span>}
                  </li>
                ))}
              </ul>
              <button type="button" className="btn-primary self-start mt-auto disabled:opacity-60" disabled={!left || busy === p.id}
                      onClick={() => add(p)} data-testid={`pack-add-${p.id}`}>
                {left ? `Add ${left} flow${left === 1 ? "" : "s"}, switched off` : "All added"}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
