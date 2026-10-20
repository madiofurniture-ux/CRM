import { useState } from "react";
import { expandLakhCroreShorthand } from "@/lib/format";

/**
 * A lakh/crore-aware drop-in for any plain `<input type="number">` currency
 * field app-wide (quote lines, invoices, payments, wallet/cashbook entries,
 * project costing, deal value, …). Type "10.1L" or "1.2Cr" and it expands to
 * the real number (1,010,000 / 12,000,000) the moment you leave the field;
 * a plain number still works exactly as before.
 *
 * While focused it shows the raw value you're editing (no commas, no
 * reformatting mid-keystroke) so typing "10.1L" isn't fought letter by
 * letter; on blur it commits the expanded number via onChange and displays
 * it with Indian comma grouping.
 *
 * `value`/`onChange` carry the real numeric value, same contract as a plain
 * number input (onChange receives a number, not an event) — swap it in by
 * replacing `<input type="number" value={x} onChange={(e) => set(+e.target.value)} />`
 * with `<CurrencyInput value={x} onChange={set} />`.
 */
export default function CurrencyInput({
  value, onChange, className = "", placeholder, disabled, autoFocus, testId, onBlur: onBlurProp, onFocus: onFocusProp, id,
  "aria-label": ariaLabel,
}) {
  const [editing, setEditing] = useState(false);
  const [raw, setRaw] = useState("");

  const commit = (text) => {
    const expanded = expandLakhCroreShorthand(text);
    const n = parseFloat(expanded);
    onChange(isNaN(n) ? 0 : n);
  };

  const display = editing
    ? raw
    : (value === "" || value === null || value === undefined ? "" : Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 }));

  return (
    <input
      id={id}
      aria-label={ariaLabel}
      type="text"
      inputMode="decimal"
      autoComplete="off"
      value={display}
      placeholder={placeholder}
      disabled={disabled}
      autoFocus={autoFocus}
      onFocus={(e) => {
        setEditing(true);
        setRaw(value === "" || value === null || value === undefined ? "" : String(value));
        e.target.select?.();
        onFocusProp?.(e);
      }}
      onChange={(e) => setRaw(e.target.value)}
      onBlur={(e) => {
        setEditing(false);
        commit(raw);
        onBlurProp?.(e);
      }}
      onKeyDown={(e) => { if (e.key === "Enter") e.target.blur(); }}
      className={className}
      data-testid={testId}
    />
  );
}
