import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api from "@/lib/api";
import EmptyState from "@/components/EmptyState";
import { GRADE_TONE } from "@/components/LeadScoreBadge";

/** Home: the highest-scoring open leads and the one thing to do for each
 * (GET /leads/scores, rule-based). */
export default function HotLeadsWidget({ limit = 5 }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    api.get("/leads/scores", { skipCache: true }).then((r) => setData(r.data)).catch(() => setData(false));
  }, []);

  if (data === false) return <EmptyState title="Lead scores are not available." />;
  if (!data) return <div className="h-24 rounded-[var(--radius-sm)] bg-[var(--color-surface-muted)] animate-pulse" />;
  const top = (data.top || []).slice(0, limit);
  const c = data.counts || {};

  return (
    <div className="space-y-2" data-testid="hot-leads">
      <div className="flex gap-1.5 flex-wrap">
        {["Hot", "Warm", "Cool", "Cold"].map((g) => (
          <span key={g} className={`text-[10px] px-1.5 py-0.5 rounded border font-semibold ${GRADE_TONE[g]}`}>{g} {c[g] || 0}</span>
        ))}
      </div>
      {top.length === 0 ? <EmptyState title="No open leads yet." /> : top.map((l) => (
        <Link key={l.id} to="/leads" className="block p-2.5 rounded-[var(--radius-sm)] border border-[var(--color-border)] hover:bg-[var(--color-surface-muted)]">
          <div className="flex items-center justify-between gap-2">
            <span className="text-sm font-medium truncate">{l.name}</span>
            <span className={`text-[10px] px-1.5 py-0.5 rounded border font-semibold ${GRADE_TONE[l.grade] || ""}`}>{l.score}</span>
          </div>
          <div className={`text-xs ${l.next_action?.urgent ? "text-[var(--color-danger)]" : "text-[var(--color-text-muted)]"}`}>
            {l.next_action?.label}{l.assigned_to ? ` · ${l.assigned_to}` : ""}
          </div>
        </Link>
      ))}
    </div>
  );
}
