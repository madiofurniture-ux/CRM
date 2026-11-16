import { useEffect, useRef, useState } from "react";
import { X, FileDown, FileSpreadsheet, Paperclip } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { isoDateIST } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { downloadFile } from "@/lib/pdf";
import useFocusTrap from "@/hooks/useFocusTrap";
import { loadPdfJs } from "@/lib/pdfjs";

const safeName = (name) => String(name || "document").replace(/[\\/:*?"<>|]+/g, "-");

/** Preview first, then download. Fetches an authenticated PDF once and draws its pages on the screen (PDF.js, so it
 * shows on a phone too, where a browser won't display a PDF inside a page), with the downloads as separate, explicit
 * actions. `path` is the API route (e.g. /quotes/{id}/pdf); `filename` is the suggested download name without an
 * extension; `excelPath`, when given, adds "Download Excel" for the same document as a workbook. */
export default function PdfPreviewModal({ path, filename, excelPath = "", saveTo = null, onSaved, onClose }) {
  const { canDo } = useAuth();
  const [savingCopy, setSavingCopy] = useState(false);
  const [url, setUrl] = useState(null);
  const [error, setError] = useState(false);
  const [pages, setPages] = useState(0);
  const [frame, setFrame] = useState(false);       // PDF.js unavailable: the browser's own viewer in an <iframe>
  const [savingExcel, setSavingExcel] = useState(false);
  const holder = useRef(null);
  const trapRef = useFocusTrap(true);

  useEffect(() => {
    let blobUrl;
    let cancelled = false;
    let doc;
    (async () => {
      let data;
      try {
        ({ data } = await api.get(path, { skipCache: true, responseType: "blob" }));
      } catch {
        if (!cancelled) setError(true);
        return;
      }
      if (cancelled) return;
      blobUrl = URL.createObjectURL(new Blob([data], { type: "application/pdf" }));
      setUrl(blobUrl);
      try {
        const lib = await loadPdfJs();
        doc = await lib.getDocument({ data: new Uint8Array(await data.arrayBuffer()) }).promise;
        if (cancelled) return;
        const box = holder.current;
        if (!box) return;
        box.replaceChildren();
        const width = Math.min(box.clientWidth - 24, 900);
        const sharp = Math.min(window.devicePixelRatio || 1, 2);
        for (let n = 1; n <= doc.numPages; n += 1) {
          const page = await doc.getPage(n);
          if (cancelled) return;
          const vp = page.getViewport({ scale: (width / page.getViewport({ scale: 1 }).width) * sharp });
          const canvas = document.createElement("canvas");
          canvas.width = vp.width;
          canvas.height = vp.height;
          canvas.style.width = `${vp.width / sharp}px`;
          canvas.style.height = `${vp.height / sharp}px`;
          canvas.className = "bg-white shadow mx-auto mb-3 block";
          canvas.setAttribute("data-testid", `pdf-preview-page-${n}`);
          canvas.setAttribute("role", "img");
          canvas.setAttribute("aria-label", `Page ${n} of ${doc.numPages}`);
          box.appendChild(canvas);
          await page.render({ canvasContext: canvas.getContext("2d"), viewport: vp }).promise;
          if (!cancelled) setPages(n);
        }
      } catch {
        if (!cancelled) setFrame(true);
      }
    })();
    return () => {
      cancelled = true;
      if (blobUrl) URL.revokeObjectURL(blobUrl);
      doc?.destroy?.();
    };
  }, [path]);

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose?.(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const download = () => {
    if (!url) return;
    const a = document.createElement("a");
    a.href = url;
    a.download = `${safeName(filename)}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  const downloadExcel = async () => {
    if (savingExcel) return;
    setSavingExcel(true);
    try { await downloadFile(excelPath, `${safeName(filename)}.xlsx`); }
    catch { toast.error("Couldn't build the Excel file"); }
    finally { setSavingExcel(false); }
  };

  // Keep this PDF on the record (`saveTo` = {entity_type, entity_id, category}): same private store and
  // `documents` grant as any attachment, named with the date so each version stays distinct.
  const saveCopy = async () => {
    if (!url || savingCopy || !saveTo) return;
    setSavingCopy(true);
    try {
      const blob = await (await fetch(url)).blob();
      const form = new FormData();
      form.append("entity_type", saveTo.entity_type);
      form.append("entity_id", saveTo.entity_id);
      form.append("category", saveTo.category || "Other");
      form.append("file", new File([blob], `${safeName(filename)} ${isoDateIST(new Date())}.pdf`, { type: "application/pdf" }));
      await api.post("/documents", form);
      toast.success("Saved to attachments");
      onSaved?.();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't save the PDF to attachments");
    } finally { setSavingCopy(false); }
  };

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-end sm:items-center justify-center sm:p-4" onClick={onClose}>
      <div ref={trapRef} role="dialog" aria-modal="true" aria-labelledby="pdf-preview-title" data-testid="pdf-preview"
           className="bg-white rounded-t-2xl sm:rounded-xl border border-[var(--border)] w-full max-w-4xl h-[92vh] sm:h-[90vh] shadow-2xl flex flex-col"
           onClick={(e) => e.stopPropagation()}>
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 sm:px-5 py-3 border-b shrink-0">
          <h3 id="pdf-preview-title" className="font-heading font-semibold text-base truncate min-w-0">{filename || "Preview"}</h3>
          <div className="flex items-center gap-2 shrink-0">
            <button onClick={download} disabled={!url} className="btn-primary text-sm disabled:opacity-50" data-testid="pdf-preview-download">
              <FileDown size={14} /> <span><span className="hidden sm:inline">Download </span>PDF</span>
            </button>
            {saveTo && canDo("documents", "create") && (
              <button onClick={saveCopy} disabled={!url || savingCopy} className="btn-ghost text-sm disabled:opacity-50" data-testid="pdf-preview-save">
                <Paperclip size={14} /> <span>{savingCopy ? "Saving…" : <>Save<span className="hidden sm:inline"> to attachments</span></>}</span>
              </button>
            )}
            {excelPath && (
              <button onClick={downloadExcel} disabled={savingExcel} className="btn-ghost text-sm disabled:opacity-50" data-testid="pdf-preview-excel">
                <FileSpreadsheet size={14} /> <span>{savingExcel ? "Building…" : <><span className="hidden sm:inline">Download </span>Excel</>}</span>
              </button>
            )}
            <button onClick={onClose} aria-label="Close preview" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
          </div>
        </div>
        <div className="flex-1 min-h-0 bg-[var(--surface-2,#f3f4f6)]">
          {error ? (
            <div className="h-full flex items-center justify-center text-sm text-[var(--ink-3)]">Couldn't load the PDF.</div>
          ) : frame && url ? (
            <iframe title={filename || "PDF preview"} src={url} className="w-full h-full border-0" />
          ) : (
            <div className="h-full overflow-auto p-3" data-testid="pdf-preview-pages">
              {pages === 0 && <div className="py-16 text-center text-sm text-[var(--ink-3)]">Building the preview…</div>}
              <div ref={holder} />
            </div>
          )}
        </div>
        <div className="px-4 sm:px-5 py-2 border-t text-xs text-[var(--ink-3)] shrink-0">
          Check it here, then download. {excelPath ? "PDF is the copy to send the customer; Excel is for your own working." : ""}
        </div>
      </div>
    </div>
  );
}
