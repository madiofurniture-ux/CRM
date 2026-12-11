import { useEffect, useState } from "react";
import { PackageCheck } from "lucide-react";
import { RelatedCard } from "@/components/record/RecordPage";
import api from "@/lib/api";
import { fmtDate } from "@/lib/format";

/** "Installed items" on a project page (GET /projects/{id}/assets): one row per window, piece or finished area,
 * written when Installation (Application for Madio Architectural Plasters) is ticked. */
export default function AssetsCard({ projectId, testid = "project-assets" }) {
  const [rows, setRows] = useState(null);
  useEffect(() => {
    if (!projectId) return;
    api.get(`/projects/${encodeURIComponent(projectId)}/assets`, { skipCache: true })
      .then(({ data }) => setRows(Array.isArray(data) ? data : [])).catch(() => setRows([]));
  }, [projectId]);
  const list = rows || [];
  return (
    <RelatedCard title="Installed items" count={list.length} icon={PackageCheck} testid={testid}>
      {rows && list.length === 0 && (
        <p className="text-xs text-[var(--color-text-muted)] py-2">Recorded when Installation (or Application) is ticked.</p>
      )}
      <ul className="divide-y divide-[var(--color-border)]">
        {list.slice(0, 30).map((a) => (
          <li key={a.id} className="py-1.5 px-1 text-sm flex justify-between gap-2" data-testid={`${testid}-row`}>
            <span className="min-w-0 truncate">{a.label}</span>
            <span className="text-xs text-[var(--color-text-muted)] shrink-0">
              {a.installed_on ? fmtDate(a.installed_on) : ""}{a.tickets ? ` · ${a.tickets} ticket${a.tickets > 1 ? "s" : ""}` : ""}
            </span>
          </li>
        ))}
      </ul>
      {list.length > 30 && <p className="text-xs text-[var(--color-text-muted)] pt-1">and {list.length - 30} more</p>}
    </RelatedCard>
  );
}
