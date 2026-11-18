import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import Topbar from "@/components/Topbar";
import EmptyState from "@/components/EmptyState";
import api from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { Stars } from "@/components/projects/ProjectFeedback";

/**
 * Customer Feedback (docs/FEEDBACK.md): every request made when a project closed, with the stars and comment the
 * customer gave; the average; and (administrator) the Google review link happy customers are offered.
 */
export default function Feedback() {
  const { user } = useAuth();
  const [d, setD] = useState(null);
  const [filter, setFilter] = useState("all");
  const [url, setUrl] = useState("");
  const [ask, setAsk] = useState(true);
  const load = useCallback(() => api.get("/feedback", { skipCache: true }).then(({ data }) => {
    setD(data); setUrl(data.settings?.google_review_url || ""); setAsk(data.settings?.ask_on_complete !== false);
  }).catch(() => setD({ rows: [], summary: {}, settings: {} })), []);
  useEffect(() => { load(); }, [load]);
  const save = async () => {
    try { await api.put("/feedback/settings", { google_review_url: url.trim(), ask_on_complete: ask }); toast.success("Saved"); load(); }
    catch (e) { toast.error(e?.response?.data?.detail?.toString?.() || "Couldn't save"); }
  };
  const s = d?.summary || {};
  const rows = (d?.rows || []).filter((r) => filter === "all" || (filter === "answered" ? r.rating : filter === "waiting"
    ? !r.rating : filter === "unhappy" ? r.rating && r.rating <= 2 : true));
  return (
    <>
      <Topbar title="Customer Feedback" subtitle={d ? `${s.answered || 0} of ${s.asked || 0} answered${s.average ? ` · average ${s.average} ★` : ""}` : "Loading…"} />
      <div className="p-4 md:p-6 space-y-4 max-w-5xl" data-testid="feedback-page">
        <div className="flex flex-wrap gap-2">
          {[["all", "All"], ["waiting", "Waiting"], ["answered", "Answered"], ["unhappy", `Unhappy (${s.unhappy || 0})`]].map(([k, l]) => (
            <button key={k} type="button" onClick={() => setFilter(k)} aria-pressed={filter === k}
                    className={`px-3 py-1.5 rounded-full text-sm border ${filter === k ? "bg-[var(--color-primary,#2563eb)] text-white border-transparent" : "bg-white"}`}>{l}</button>
          ))}
        </div>
        {!rows.length ? <EmptyState title={d?.rows?.length ? "Nothing here." : "No feedback asked for yet."}
          tip="A request is made when a project moves to Completed. Send it from the project page." /> : (
          <ul className="divide-y rounded-xl border bg-white" data-testid="feedback-rows">
            {rows.map((r) => (
              <li key={r.id} className="p-3 flex flex-wrap items-start gap-3">
                <Link to={`/projects/${r.project_id}`} className="min-w-0 flex-1 hover:underline">
                  <div className="text-sm font-medium">{r.customer || "—"}</div>
                  <div className="text-xs text-[var(--color-text-muted,#6b7280)]">{r.project_label}{r.division ? ` · ${r.division}` : ""}</div>
                  {r.comment && <p className="text-sm italic mt-1">“{r.comment}”</p>}
                </Link>
                <div className="text-right space-y-1">
                  {r.rating ? <Stars value={r.rating} /> : <span className="text-xs text-[var(--color-text-muted,#6b7280)]">{r.status}</span>}
                  <div className="text-[11px] text-[var(--color-text-muted,#6b7280)]">{fmtDate(r.answered_at || r.asked_at || r.created_at)}</div>
                </div>
              </li>
            ))}
          </ul>
        )}
        {user?.role === "admin" && (
          <div className="rounded-xl border bg-white p-4 space-y-3" data-testid="feedback-settings">
            <h3 className="text-sm font-semibold">Google reviews</h3>
            <label className="block text-xs text-[var(--color-text-muted,#6b7280)]">Your Google review link (from Google Business Profile → Ask for reviews)
              <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://g.page/r/…/review"
                     className="mt-1 w-full px-3 py-2 rounded-lg border text-sm text-[var(--color-text,#111)]" data-testid="feedback-google-url" />
            </label>
            <p className="text-xs text-[var(--color-text-muted,#6b7280)]">Customers who give 4 or 5 stars are offered it. Nothing is posted for them.</p>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={ask} onChange={(e) => setAsk(e.target.checked)} /> Make a feedback request when a project is Completed
            </label>
            <button type="button" onClick={save} className="btn-primary text-sm" data-testid="feedback-settings-save">Save</button>
          </div>
        )}
      </div>
    </>
  );
}
