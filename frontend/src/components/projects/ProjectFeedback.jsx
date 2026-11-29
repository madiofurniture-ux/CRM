import { useCallback, useEffect, useState } from "react";
import { MessageCircle, Star, Copy } from "lucide-react";
import { toast } from "sonner";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { waHref } from "@/components/products/productText";

/** The customer's feedback link (docs/FEEDBACK.md): the app's own address + /f/<token>. */
export const feedbackLink = (token) => `${window.location.origin}/f/${token}`;

/** The message staff send (same wording as feedback.ASK on the server). */
export function askText(req, company) {
  const name = String(req.customer || "").trim().split(" ")[0] || "there";
  const division = req.division === "D&W" ? "Doors & Windows" : req.division;
  const what = division ? `${division} project` : "project";
  return `Hi ${name}, thank you for choosing ${company || "us"}! Your ${what} is complete. We'd love to hear how we did - `
    + `it takes under a minute: ${feedbackLink(req.token)}`;
}

export function Stars({ value, size = 14 }) {
  return (
    <span className="inline-flex" aria-label={`${value} out of 5 stars`}>
      {[1, 2, 3, 4, 5].map((n) => <Star key={n} size={size} className={n <= value ? "fill-amber-400 text-amber-400" : "text-gray-300"} />)}
    </span>
  );
}

/** Customer feedback on a project page: ask for it (WhatsApp with the link ready), then see the stars and comment. */
export default function ProjectFeedback({ projectId, stage }) {
  const { canDo } = useAuth();
  const [d, setD] = useState(null);
  const load = useCallback(() => api.get(`/projects/${projectId}/feedback`, { skipCache: true })
    .then(({ data }) => setD(data)).catch(() => setD(null)), [projectId]);
  useEffect(() => { load(); }, [load, stage]);
  if (!d) return null;
  const req = d.request;
  const canEdit = canDo("projects", "edit");
  if (!req && stage !== "Completed" && !canEdit) return null;

  const make = async () => {
    try { await api.post(`/projects/${projectId}/feedback`); load(); } catch { toast.error("Couldn't make the feedback request"); }
  };
  const sent = () => api.post(`/projects/${projectId}/feedback/sent`).then(load).catch(() => {});
  const copy = async () => {
    try { await navigator.clipboard.writeText(feedbackLink(req.token)); toast.success("Link copied"); sent(); }
    catch { toast.error("Couldn't copy the link"); }
  };
  return (
    <div className="rounded-xl border border-[var(--color-border,#e5e7eb)] bg-white p-4 space-y-2" data-testid="project-feedback">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">Customer feedback</h3>
        {req && <span className="text-xs text-[var(--color-text-muted,#6b7280)]">{req.status}{req.sent_count > 1 ? ` · asked ${req.sent_count}×` : ""}</span>}
      </div>
      {!req ? (
        <div className="text-sm text-[var(--color-text-muted,#6b7280)] flex items-center justify-between gap-3">
          <span>{stage === "Completed" ? "No feedback asked for yet." : "Asked for automatically when the project is Completed."}</span>
          {canEdit && <button type="button" onClick={make} className="btn-ghost text-xs" data-testid="feedback-make">Ask now</button>}
        </div>
      ) : req.rating ? (
        <div className="space-y-1" data-testid="feedback-answer">
          <Stars value={req.rating} size={18} />
          {req.comment && <p className="text-sm italic">“{req.comment}”</p>}
          <p className="text-xs text-[var(--color-text-muted,#6b7280)]">
            {req.rating >= 4 ? (d.google_review_url ? "They were offered your Google review link." : "Add a Google review link in Customer Feedback to invite happy customers to post one.")
              : "Call them to put it right."}</p>
        </div>
      ) : canEdit ? (
        <div className="flex flex-wrap gap-2">
          {req.phone && (
            <a href={waHref(req.phone, askText(req, d.company))} target="_blank" rel="noreferrer" onClick={sent}
               className="px-3 py-1.5 rounded-lg bg-[#25D366] text-white text-sm font-semibold flex items-center gap-1.5"
               data-testid="feedback-wa"><MessageCircle size={14} /> Ask on WhatsApp</a>
          )}
          <button type="button" onClick={copy} className="btn-ghost text-sm" data-testid="feedback-copy"><Copy size={14} /> Copy link</button>
        </div>
      ) : <p className="text-sm text-[var(--color-text-muted,#6b7280)]">Waiting for the customer's answer.</p>}
    </div>
  );
}
