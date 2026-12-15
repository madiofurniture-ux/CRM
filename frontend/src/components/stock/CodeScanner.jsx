import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";

/** Phones whose browser can read a QR / barcode from the camera (Chrome on Android; not iPhone Safari). */
export const canScanCodes = () => typeof window !== "undefined" && "BarcodeDetector" in window
  && !!navigator.mediaDevices?.getUserMedia;

/**
 * Reads a price tag's QR or barcode with the back camera and hands back what it read (docs/PRICE_TAGS.md
 * "Where a scan opens"). The same reading as Store Walk's scanner, in a plain overlay for stock screens.
 */
export default function CodeScanner({ onCode, onClose, title = "Scan a price tag" }) {
  const video = useRef(null);
  const cb = useRef(onCode);
  cb.current = onCode;
  const [err, setErr] = useState("");
  useEffect(() => {
    let stream; let stop = false; let timer;
    (async () => {
      try {
        const got = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        // Closed while the camera permission was being asked: the clean-up below already ran without a stream, so
        // turn this one off here or the camera stays on after the overlay has gone.
        if (stop) { got.getTracks().forEach((t) => t.stop()); return; }
        stream = got;
        video.current.srcObject = stream;
        await video.current.play();
        if (stop) return;
        const det = new window.BarcodeDetector();
        const tick = async () => {
          if (stop) return;
          try {
            const found = await det.detect(video.current);
            if (found?.length) { cb.current(found[0].rawValue); return; }
          } catch { /* frame not ready */ }
          timer = setTimeout(tick, 250);
        };
        tick();
      } catch { if (!stop) setErr("The camera isn't available. Allow camera access, or search by code instead."); }
    })();
    return () => { stop = true; clearTimeout(timer); stream?.getTracks().forEach((t) => t.stop()); };
  }, []);
  return (
    <div className="fixed inset-0 z-[70] bg-black/70 flex items-end sm:items-center justify-center" data-testid="code-scanner">
      <div className="bg-white w-full sm:max-w-md rounded-t-2xl sm:rounded-2xl p-4 space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1"><X size={18} /></button>
        </div>
        {err ? <div className="text-sm text-red-600">{err}</div>
          : <video ref={video} playsInline muted className="w-full rounded-xl bg-black aspect-[4/3] object-cover" />}
        <p className="text-xs text-[var(--ink-3)]">Point at the QR code or barcode on the tag.</p>
      </div>
    </div>
  );
}
