import { useEffect, useState } from "react";
import { UserRound } from "lucide-react";

/** "Customer won't share a phone number? Enter the name only."
 *
 * A customer record needs a mobile number, but some customers (often ones an architect brings) won't give one.
 * This lets the quotation (or moodboard) carry just the customer's name: no customer record is made, and the
 * phone stays empty. Linking a real customer later (CustomerProjectPicker) replaces the typed name.
 *
 * value: the typed name in use ("" = none). onSave(name): "" removes it. */
export default function NameOnlyCustomer({ value = "", onSave, disabled = false, testid = "name-only" }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(value);
  useEffect(() => { setName(value); }, [value]);

  const save = () => {
    const n = name.replace(/\s+/g, " ").trim();
    if (!n) return;
    onSave(n);
    setOpen(false);
  };

  if (value && !open) {
    return (
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs" data-testid={testid}>
        <span className="inline-flex items-center gap-1 text-[var(--color-text)]">
          <UserRound size={12} aria-hidden="true" /> For <b>{value}</b>
          <span className="text-[var(--color-text-muted)]">(name only, no phone)</span>
        </span>
        {!disabled && (
          <>
            <button type="button" onClick={() => setOpen(true)} className="text-[var(--color-primary)] font-medium">Change</button>
            <button type="button" onClick={() => onSave("")} className="text-[var(--color-danger)]" data-testid={`${testid}-remove`}>Remove</button>
          </>
        )}
      </div>
    );
  }
  if (disabled) return null;
  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)} data-testid={`${testid}-open`}
              className="mt-1.5 text-xs text-[var(--color-primary)] font-medium">
        Customer won't share a phone number? Enter the name only
      </button>
    );
  }
  return (
    <div className="mt-1.5 space-y-1" data-testid={`${testid}-form`}>
      <div className="flex gap-2">
        <input value={name} maxLength={120} autoFocus onChange={(e) => setName(e.target.value)}
               onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); save(); } }}
               placeholder="Customer's name" aria-label="Customer's name (no phone)" data-testid={`${testid}-input`}
               className="flex-1 min-w-0 min-h-[36px] px-2.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] text-sm outline-none focus:border-[var(--color-primary)]" />
        <button type="button" onClick={save} disabled={!name.trim()} data-testid={`${testid}-save`}
                className="min-h-[36px] px-3 rounded-md bg-[var(--color-primary)] text-white text-xs font-semibold disabled:opacity-50">Use name</button>
        <button type="button" onClick={() => { setName(value); setOpen(false); }} className="text-xs text-[var(--color-text-muted)]">Cancel</button>
      </div>
      <p className="text-[11px] text-[var(--color-text-muted)]">
        The quotation shows this name without a phone number. No customer record is made; link one later once you have their number.
      </p>
    </div>
  );
}
