import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Download, ExternalLink, FileText } from "lucide-react";
import { API } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";

/** What a customer sees when they open the quotation link sent on WhatsApp (/q/:token; docs/WHATSAPP.md
 * "Composer and quotation links"). No login: the link is the permission. Phones open the PDF in their own viewer;
 * wider screens also show it on the page. */
export default function PublicQuote() {
  const { token } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const base = `${API}/public/quotes/${encodeURIComponent(token)}`;

  useEffect(() => {
    let live = true;
    fetch(base, { headers: { Accept: "application/json" } })
      .then(async (r) => {
        const body = await r.json().catch(() => ({}));
        if (!live) return;
        if (r.ok) { setData(body); document.title = `Quotation ${body.quote_no}${body.company ? ` · ${body.company}` : ""}`; }
        else setError(typeof body.detail === "string" ? body.detail : "This link isn't valid.");
      })
      .catch(() => live && setError("Couldn't reach the server. Check your connection and try again."));
    return () => { live = false; };
  }, [base]);

  const muted = "text-[var(--color-text-muted,#666)]";
  const card = "rounded-xl border border-[var(--color-border,#e5e5e5)] bg-[var(--color-surface,#fff)]";
  return (
    <div className="min-h-screen bg-[var(--color-bg,#f3f3f3)] text-[var(--color-text,#181818)]" data-testid="public-quote">
      <header className="border-b border-[var(--color-border,#e5e5e5)] bg-[var(--color-surface,#fff)]">
        <div className="max-w-5xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
          <span className="font-semibold tracking-wide truncate">{data?.company || " "}</span>
          <span className={`text-xs ${muted}`}>Quotation</span>
        </div>
      </header>
      <main className="max-w-5xl mx-auto px-4 py-6 space-y-4">
        {!data && !error && <div className={`text-sm ${muted}`}>Opening…</div>}
        {error && (
          <div className={`${card} p-8 text-center space-y-2`} data-testid="public-quote-error">
            <FileText className="mx-auto opacity-40" size={32} aria-hidden="true" />
            <p className="font-medium">{error}</p>
          </div>
        )}
        {data && (
          <>
            <div className={`${card} p-5 flex flex-wrap items-center justify-between gap-4`}>
              <div className="min-w-0">
                {data.customer_name && <div className={`text-sm ${muted}`}>For {data.customer_name}</div>}
                <h1 className="text-xl font-semibold leading-tight">Quotation {data.quote_no}</h1>
                <div className={`text-sm ${muted}`}>
                  {[data.division, data.date && `dated ${fmtDate(data.date)}`, data.valid_until && `valid until ${data.valid_until}`]
                    .filter(Boolean).join(" · ")}
                </div>
                {data.grand_total > 0 && <div className="text-lg font-semibold mt-1" data-testid="public-quote-total">{inrFull(data.grand_total)}</div>}
              </div>
              <div className="flex flex-wrap gap-2">
                <a href={base + "/pdf"} target="_blank" rel="noreferrer" data-testid="public-quote-open"
                   className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[var(--color-primary,#0176d3)] text-white text-sm">
                  <ExternalLink size={15} /> Open PDF</a>
                <a href={base + "/pdf?download=true"} data-testid="public-quote-download"
                   className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-[var(--color-border,#e5e5e5)] text-sm">
                  <Download size={15} /> Download</a>
              </div>
            </div>
            <iframe title={`Quotation ${data.quote_no}`} src={base + "/pdf"}
                    className="hidden md:block w-full h-[78vh] rounded-xl border border-[var(--color-border,#e5e5e5)] bg-white" />
            <p className={`text-xs ${muted} text-center`}>Questions? Reply on WhatsApp and we'll get back to you.</p>
          </>
        )}
      </main>
    </div>
  );
}
