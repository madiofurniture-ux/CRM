import { useState } from "react";
import { ImageOff } from "lucide-react";

/** A picture that never breaks the page: lazy, fixed aspect box, and a calm
 * placeholder when there is none or it fails to load. */
export default function ProductImage({ src, alt, className = "", ratio = "4 / 3", contain = false, eager = false }) {
  const [bad, setBad] = useState(false);
  const ok = src && !bad;
  return (
    <div className={`relative overflow-hidden bg-[var(--color-surface-2,#f4f4f2)] ${className}`} style={{ aspectRatio: ratio }}>
      {ok ? (
        <img
          src={src}
          alt={alt || ""}
          loading={eager ? "eager" : "lazy"}
          decoding="async"
          onError={() => setBad(true)}
          className={`absolute inset-0 w-full h-full ${contain ? "object-contain" : "object-cover"}`}
        />
      ) : (
        <div role="img" aria-label={alt ? `No picture for ${alt}` : "No picture"}
             className="absolute inset-0 flex flex-col items-center justify-center gap-1 text-[var(--color-text-muted)]">
          <ImageOff size={22} strokeWidth={1.5} />
          <span className="text-[11px]">Picture not available</span>
        </div>
      )}
    </div>
  );
}
