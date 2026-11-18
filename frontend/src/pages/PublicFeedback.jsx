import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Star, ExternalLink } from "lucide-react";
import { API } from "@/lib/api";

/**
 * The customer's feedback page (docs/FEEDBACK.md), opened from the link sent after their project closed. No login:
 * the link's token is the key. 1-5 stars and a comment, once; a happy customer is then offered the company's Google
 * review link. Shows nothing about money, staff or other customers.
 */
export default function PublicFeedback() {
  const { token } = useParams();
  const base = `${API}/public/feedback/${encodeURIComponent(token || "")}`;
  const [page, setPage] = useState(null);
  const [state, setState] = useState("loading");          // loading | ready | missing
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch(base, { headers: { Accept: "application/json" } })
      .then((r) => (r.ok ? r.json() : Promise.reject(r)))
      .then((d) => { setPage(d); setState("ready"); })
      .catch(() => setState("missing"));
  }, [base]);

  const send = async () => {
    if (!rating || busy) return;
    setBusy(true);
    setError("");
    try {
      const r = await fetch(base, { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ rating, comment }) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || "Couldn't send that. Please try again.");
      setPage(d);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <div className="min-h-screen bg-[#f6f7f9] flex items-start sm:items-center justify-center p-4" data-testid="public-feedback">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-sm border border-gray-200 p-6 space-y-5 text-gray-900">
        {state === "loading" && <p className="text-center text-gray-500">Loading…</p>}
        {state === "missing" && <p className="text-center text-gray-600">This link isn't valid any more.</p>}
        {state === "ready" && page && (
          <>
            <div className="text-center space-y-2">
              {page.logo_url ? <img src={page.logo_url} alt={page.company} className="h-10 mx-auto object-contain" />
                : <div className="text-lg font-semibold">{page.company}</div>}
              <h1 className="text-xl font-semibold">{page.answered ? "Thank you!" : `Hi${page.customer ? ` ${page.customer}` : ""}, how did we do?`}</h1>
              {page.project && !page.answered && <p className="text-sm text-gray-500">{page.project}</p>}
            </div>
            {page.answered ? (
              <div className="text-center space-y-4" data-testid="feedback-thanks">
                <Stars value={page.rating} />
                {page.google_review_url ? (
                  <>
                    <p className="text-sm text-gray-600">We're so glad you're happy. Would you share it on Google? It helps other families find us.</p>
                    <a href={page.google_review_url} target="_blank" rel="noopener noreferrer"
                       className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-[#1a73e8] text-white font-semibold"
                       data-testid="feedback-google"><ExternalLink size={16} /> Write a Google review</a>
                  </>
                ) : <p className="text-sm text-gray-600">Your feedback has reached our team. We'll be in touch if anything needs putting right.</p>}
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex justify-center gap-2" role="radiogroup" aria-label="Your rating">
                  {[1, 2, 3, 4, 5].map((n) => (
                    <button key={n} type="button" role="radio" aria-checked={rating === n} aria-label={`${n} star${n > 1 ? "s" : ""}`}
                            onClick={() => setRating(n)} className="p-1" data-testid={`feedback-star-${n}`}>
                      <Star size={36} className={n <= rating ? "fill-amber-400 text-amber-400" : "text-gray-300"} />
                    </button>
                  ))}
                </div>
                <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={4} maxLength={2000}
                          placeholder="Anything you'd like to tell us? (optional)" aria-label="Your comments"
                          className="w-full rounded-xl border border-gray-300 p-3 text-base outline-none focus:border-[#1a73e8]"
                          data-testid="feedback-comment" />
                {error && <p className="text-sm text-red-600">{error}</p>}
                <button type="button" onClick={send} disabled={!rating || busy}
                        className="w-full py-3 rounded-xl bg-gray-900 text-white font-semibold disabled:opacity-40"
                        data-testid="feedback-send">{busy ? "Sending…" : "Send feedback"}</button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function Stars({ value }) {
  return (
    <div className="flex justify-center gap-1" aria-label={`${value} out of 5 stars`}>
      {[1, 2, 3, 4, 5].map((n) => <Star key={n} size={28} className={n <= value ? "fill-amber-400 text-amber-400" : "text-gray-300"} />)}
    </div>
  );
}
