import { useCallback, useEffect, useState } from "react";
import { Palette } from "lucide-react";
import { RelatedCard } from "@/components/record/RecordPage";
import api, { formatApiError } from "@/lib/api";
import { toast } from "sonner";

const TONE = { Approved: "text-green-700", Rejected: "text-red-700", Proposed: "text-amber-700" };

/** "Finish selections" on a Madio Architectural Plasters project page (docs/DATA_MODEL_FIXES.md "Finish selections"):
 * shade / texture / sheen per area, Proposed → Approved (customer's name) or Rejected. Sample Approval and the order
 * need an approved finish. */
export default function FinishSelectionsCard({ projectId, testid = "project-finishes" }) {
  const [rows, setRows] = useState(null);
  const [form, setForm] = useState(null);
  const load = useCallback(() => {
    if (!projectId) return;
    api.get(`/finish-selections?project_id=${encodeURIComponent(projectId)}`, { skipCache: true })
      .then(({ data }) => setRows(Array.isArray(data) ? data : [])).catch(() => setRows([]));
  }, [projectId]);
  useEffect(() => { load(); }, [load]);
  const call = async (fn, ok) => {
    try { await fn(); toast.success(ok); load(); return true; } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Could not save"); return false;
    }
  };
  const add = async () => {
    if (await call(() => api.post("/finish-selections", { project_id: projectId, ...form }), "Finish added")) setForm(null);
  };
  const approve = (s) => {
    const who = window.prompt("Who approved it? (customer's name)");
    if (who) call(() => api.post(`/finish-selections/${s.id}/approve`, { approved_by_customer: who }), "Approved");
  };
  const reject = (s) => call(() => api.post(`/finish-selections/${s.id}/reject`, {}), "Marked rejected");
  const list = rows || [];
  const field = (k, label) => (
    <input className="w-full border rounded px-2 py-1 text-sm" placeholder={label} value={form[k] || ""}
      data-testid={`${testid}-${k}`} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
  );
  return (
    <RelatedCard title="Finish selections" count={list.length} icon={Palette} testid={testid}
      action={!form && <button className="text-xs text-[var(--color-primary)] hover:underline" data-testid={`${testid}-new`}
        onClick={() => setForm({ shade: "", code: "", texture: "", sheen: "", area_name: "", area_sqft: "" })}>Add a finish</button>}>
      {form && (
        <div className="grid grid-cols-2 gap-2 py-2" data-testid={`${testid}-form`}>
          {field("shade", "Shade")}{field("code", "Code")}{field("texture", "Texture")}{field("sheen", "Sheen")}
          {field("area_name", "Area")}{field("area_sqft", "Sq ft")}
          <div className="col-span-2 flex justify-end gap-2">
            <button className="btn-ghost text-xs" onClick={() => setForm(null)}>Cancel</button>
            <button className="btn-primary text-xs" onClick={add} data-testid={`${testid}-save`}>Add</button>
          </div>
        </div>
      )}
      {rows && list.length === 0 && !form && (
        <p className="text-xs text-[var(--color-text-muted)] py-2">No finish yet. Sample Approval and the order need one the customer approved.</p>
      )}
      <ul className="divide-y divide-[var(--color-border)]">
        {list.map((s) => (
          <li key={s.id} className="py-1.5 px-1 text-sm flex justify-between gap-2" data-testid={`${testid}-row`}>
            <span className="min-w-0">
              <span className="font-semibold">{[s.shade, s.code].filter(Boolean).join(" · ") || s.texture}</span>
              <span className="block text-xs text-[var(--color-text-muted)]">
                {[s.texture, s.sheen, s.area_name, s.area_sqft ? `${s.area_sqft} sq ft` : ""].filter(Boolean).join(" · ")}
                {s.approved_by_customer ? ` · by ${s.approved_by_customer}` : ""}
              </span>
            </span>
            <span className="flex items-center gap-2 shrink-0">
              <span className={`text-xs font-semibold ${TONE[s.status] || ""}`} data-testid={`${testid}-status`}>{s.status}</span>
              {s.status !== "Approved" && <button className="text-xs underline" onClick={() => approve(s)} data-testid={`${testid}-approve`}>Approve</button>}
              {s.status === "Proposed" && <button className="text-xs underline" onClick={() => reject(s)}>Reject</button>}
            </span>
          </li>
        ))}
      </ul>
    </RelatedCard>
  );
}
