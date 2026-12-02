import { COUNTRY_CODES, splitPhone } from "@/lib/phone";

/**
 * A phone number with its country code: a code picker (+91 India by default; a stored code that isn't on the list
 * stays shown) beside the number. The number is checked on the server per code (lifecycle.normalize_phone_for_country:
 * +91 must be an Indian mobile, other codes 6–14 digits). A number pasted (or left on blur) with its own "+<code>",
 * say "+971 50 123 4567", moves its code into the picker and keeps the national number in the box, as Salesforce's
 * phone fields do.
 */
export default function PhoneField({ value, code, onChange, onCodeChange, id, testId = "phone", className = "", invalid = false,
                                     disabled = false, placeholder, describedBy, ariaLabel, inputClassName }) {
  const c = String(code || "+91");
  const codes = COUNTRY_CODES.some((x) => x.code === c) ? COUNTRY_CODES : [...COUNTRY_CODES, { code: c, label: c }];
  // "+971 50 123 4567" → picker +971, box "501234567". Only for a number that carries its own + / 00 code.
  const takeOwnCode = (v) => {
    const t = String(v || "").trim();
    if (!onCodeChange || !(t.startsWith("+") || t.startsWith("00"))) return false;
    const p = splitPhone(t, c);
    if (!p || !p[1]) return false;
    if (p[0] !== c) onCodeChange(p[0]);
    onChange(p[1]);
    return true;
  };
  const border = invalid ? "border-[var(--color-danger,#dc2626)]" : "border-[var(--color-border,#e5e7eb)]";
  return (
    <div className="flex gap-2 min-w-0">
      <select aria-label="Country code" value={c} disabled={disabled} onChange={(e) => onCodeChange(e.target.value)}
              className={`px-2 py-2 rounded-lg border ${border} bg-[var(--color-surface,#fff)] text-sm w-[6.5rem] shrink-0 disabled:opacity-60`}
              data-testid={`${testId}-cc`}>
        {codes.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
      </select>
      <input id={id} type="tel" inputMode="tel" value={value ?? ""} disabled={disabled} aria-describedby={describedBy} aria-label={ariaLabel}
             aria-invalid={invalid || undefined} onChange={(e) => {
               const v = e.target.value;
               if (v.length - String(value ?? "").length > 1 && takeOwnCode(v)) return;    // pasted
               onChange(v);
             }}
             onBlur={(e) => takeOwnCode(e.target.value)}
             placeholder={placeholder ?? (c === "+91" ? "9876543210" : "Phone number")}
             className={inputClassName || `flex-1 min-w-0 px-3 py-2 rounded-lg border ${border} bg-[var(--color-surface,#fff)] text-sm outline-none disabled:opacity-60 ${className}`}
             data-testid={testId} />
    </div>
  );
}
