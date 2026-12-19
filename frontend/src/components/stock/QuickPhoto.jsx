import { useState } from "react";
import { Camera, Loader2 } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { shrinkForUpload } from "@/lib/image";

/**
 * A camera button on a stock card that has no picture yet: walk the showroom, tap, shoot, done, without opening the
 * item. The photo is made small on the phone, cleaned up on the server and becomes the main picture.
 * docs/STOCK_PICTURES.md "Pictures from the stock list".
 */
export default function QuickPhoto({ itemId, onAdded, className = "" }) {
  const [busy, setBusy] = useState(false);

  const send = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      const small = await shrinkForUpload(file);
      const fd = new FormData();
      fd.append("files", small);
      fd.append("clean", "true");
      fd.append("main", "true");
      const { data } = await api.post(`/inventory/${itemId}/pictures`, fd, { timeout: 120000 });
      toast.success("Picture added");
      onAdded?.(data);
    } catch (e) {
      toast.error(e?.message && !e.response ? e.message : (formatApiError(e?.response?.data?.detail) || "Couldn't add the picture"));
    } finally { setBusy(false); }
  };

  return (
    <label className={`inline-flex items-center gap-1 rounded-lg bg-white/95 border border-[var(--border)] px-2.5 py-1.5 text-xs font-medium cursor-pointer shadow-sm ${className}`}
           onClick={(e) => e.stopPropagation()} data-testid={`quick-photo-${itemId}`}>
      {busy ? <Loader2 size={14} className="animate-spin" /> : <Camera size={14} />} {busy ? "Adding…" : "Add photo"}
      <input type="file" accept="image/*" capture="environment" className="hidden" disabled={busy}
             data-testid={`quick-photo-input-${itemId}`}
             onChange={(e) => { send(e.target.files?.[0]); e.target.value = ""; }} />
    </label>
  );
}
