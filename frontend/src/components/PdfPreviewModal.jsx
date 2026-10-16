import { useEffect, useState } from "react";
import { X, Download } from "lucide-react";
import api from "@/lib/api";
import useFocusTrap from "@/hooks/useFocusTrap";

/** Fetches an authenticated PDF once and shows it inline (an <iframe> over
 * the blob), with its own Download button — so "Preview" shows the PDF
 * instead of silently saving it, and Download is a separate, explicit
 * action. `path` is the API route (e.g. /quotes/{id}/pdf); `filename` is
 * the suggested download name (without the .pdf extension). */
export default function PdfPreviewModal({ path, filename, onClose }) {
  const [url, setUrl] = useState(null);
  const [error, setError] = useState(false);
  const trapRef = useFocusTrap(true);

  useEffect(() => {
    let blobUrl;
    let cancelled = false;
    (async () => {
      try {
        const { data } = await api.get(path, { skipCache: true, responseType: "blob" });
        if (cancelled) return;
        blobUrl = URL.createObjectURL(new Blob([data], { type: "application/pdf" }));
        setUrl(blobUrl);
      } catch {
        if (!cancelled) setError(true);
      }
    })();
    return () => {
      cancelled = true;
      if (blobUrl) URL.revokeObjectURL(blobUrl);
    };
  }, [path]);

  const download = () => {
    if (!url) return;
    const a = document.createElement("a");
    a.href = url;
    a.download = `${String(filename || "document").replace(/[\\/:*?"<>|]+/g, "-")}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-end sm:items-center justify-center sm:p-4" onClick={onClose}>
      <div ref={trapRef} role="dialog" aria-modal="true" aria-labelledby="pdf-preview-title"
           className="bg-white rounded-t-2xl sm:rounded-xl border border-[var(--border)] w-full max-w-4xl h-[92vh] sm:h-[90vh] shadow-2xl flex flex-col"
           onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-3 border-b shrink-0">
          <h3 id="pdf-preview-title" className="font-heading font-semibold text-base truncate">{filename || "Preview"}</h3>
          <div className="flex items-center gap-2 shrink-0">
            <button onClick={download} disabled={!url} className="btn-ghost text-sm disabled:opacity-50" data-testid="pdf-preview-download">
              <Download size={14} /> Download
            </button>
            <button onClick={onClose} aria-label="Close preview" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
          </div>
        </div>
        <div className="flex-1 min-h-0">
          {error ? (
            <div className="h-full flex items-center justify-center text-sm text-[var(--ink-3)]">Couldn't load the PDF.</div>
          ) : url ? (
            <iframe title={filename || "PDF preview"} src={url} className="w-full h-full border-0" />
          ) : (
            <div className="h-full flex items-center justify-center text-sm text-[var(--ink-3)]">Building the PDF…</div>
          )}
        </div>
      </div>
    </div>
  );
}
