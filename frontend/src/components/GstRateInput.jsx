import { useEffect, useState } from "react";

/** A quotation's GST rate: the usual slabs, or any % typed (a part-billed order is quoted at an effective rate,
 *  e.g. 18% on half the value = 9%). The server accepts 0 to 28. With `defaultLabel`, a blank value is offered
 *  first and means "leave it to the division's standard rate". */
const GST_CHOICES = [0, 5, 12, 18, 28];

export default function GstRateInput({ value, onChange, defaultLabel = "", className = "", testId = "quote-gst" }) {
  const blank = value === "" || value == null;
  const listed = blank ? !!defaultLabel : GST_CHOICES.includes(Number(value));
  const [other, setOther] = useState(!listed);
  useEffect(() => { if (!listed) setOther(true); }, [listed]);
  const box = `px-2 py-1.5 rounded border border-[var(--border)] bg-white text-sm ${className}`;
  return (
    <span className="inline-flex items-center gap-1">
      <select value={other ? "other" : (blank ? "" : String(Number(value)))} data-testid={testId} aria-label="GST rate" className={box}
              onChange={(e) => {
                const v = e.target.value;
                if (v === "other") { setOther(true); if (blank) onChange(18); return; }
                setOther(false);
                onChange(v === "" ? "" : Number(v));
              }}>
        {defaultLabel && <option value="">{defaultLabel}</option>}
        {GST_CHOICES.map((r) => <option key={r} value={r}>{r}%</option>)}
        <option value="other">Other %</option>
      </select>
      {other && (
        <input type="number" min="0" max="28" step="0.5" inputMode="decimal" value={blank ? "" : value} aria-label="GST % (0 to 28)"
               onChange={(e) => onChange(e.target.value === "" ? "" : Math.min(28, Math.max(0, parseFloat(e.target.value) || 0)))}
               className={`${box} w-16 text-right font-mono`} data-testid={`${testId}-other`} />
      )}
    </span>
  );
}
