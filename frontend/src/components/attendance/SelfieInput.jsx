import { useRef } from "react";
import { Camera, X } from "lucide-react";
import { toast } from "sonner";

/**
 * A selfie from the phone's front camera (or a file on a computer), shrunk in the browser to a 480 px JPEG data URL.
 * The check-in stores it as evidence; only an admin can open it later (attendance raw record).
 */
export default function SelfieInput({ value, onChange, required }) {
  const ref = useRef(null);
  const take = (file) => {
    if (!file) return;
    if (!/^image\//.test(file.type)) { toast.error("That isn't a photo"); return; }
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1, 480 / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * scale);
      c.height = Math.round(img.height * scale);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      onChange(c.toDataURL("image/jpeg", 0.75));
      URL.revokeObjectURL(img.src);
    };
    img.onerror = () => toast.error("Couldn't read that photo");
    img.src = URL.createObjectURL(file);
  };
  return (
    <div>
      <label className="block text-xs font-semibold text-[var(--color-text-muted)] mb-1">
        <Camera size={13} className="inline mr-1" /> Selfie {required ? "(required)" : "(optional)"}
      </label>
      {value ? (
        <div className="flex items-center gap-2">
          <img src={value} alt="Your selfie" className="w-12 h-12 rounded-lg object-cover border border-[var(--color-border)]" />
          <button type="button" onClick={() => onChange("")} className="text-xs flex items-center gap-1 text-[var(--color-text-muted)] hover:text-[var(--color-text)]">
            <X size={13} /> Retake
          </button>
        </div>
      ) : (
        <button type="button" onClick={() => ref.current?.click()} data-testid="selfie-take"
          className="w-full px-3 py-2 text-sm rounded-xl border border-dashed border-[var(--color-border)] text-[var(--color-text-muted)] hover:border-[var(--color-primary)] flex items-center gap-2">
          <Camera size={15} /> Take selfie
        </button>
      )}
      <input ref={ref} type="file" accept="image/*" capture="user" className="hidden" data-testid="selfie-input"
        onChange={(e) => { take(e.target.files?.[0]); e.target.value = ""; }} />
    </div>
  );
}
