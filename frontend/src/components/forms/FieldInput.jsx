import { useId } from "react";
import SearchSelect from "@/components/SearchSelect";
import PhoneField from "@/components/PhoneField";
import ReferencePicker from "@/components/ReferencePicker";

const base = "w-full px-3 py-2 rounded-lg border bg-[var(--color-surface)] text-sm disabled:opacity-60 disabled:cursor-not-allowed";

/** One configured field. Labelled, with help and error wired to the control; read-only fields are shown disabled with a reason. */
export default function FieldInput({ field, value, onChange, error, code, onCodeChange, link, onLinkChange }) {
  const id = useId();
  const disabled = !field.editable;
  const border = error ? "border-[var(--color-danger)]" : "border-[var(--color-border)]";
  const describedBy = [field.help && `${id}-help`, error && `${id}-err`, disabled && `${id}-ro`].filter(Boolean).join(" ") || undefined;
  const common = { id, disabled, "aria-describedby": describedBy, "aria-invalid": error ? true : undefined, "data-testid": `ff-${field.key}` };
  let control;
  if (field.type === "boolean") {
    control = <input type="checkbox" {...common} checked={!!value} onChange={(e) => onChange(e.target.checked)} className="h-4 w-4" />;
  } else if (field.picker === "reference" && onLinkChange) {
    // Who referred them: picked from the company's records (linked) or typed.
    control = <ReferencePicker id={id} disabled={disabled} invalid={!!error} describedBy={describedBy} testId={common["data-testid"]}
                               value={{ reference: value ?? "", ...(link || {}) }}
                               onChange={(v) => { onChange(v.reference); onLinkChange(v); }} />;
  } else if (field.options_source && field.options?.length) {
    // A Master Data list (lead sources, divisions…): type to filter it, then pick. A value an older record holds that
    // is no longer on the list stays shown.
    const opts = value && !field.options.includes(value) ? [...field.options, value] : field.options;
    control = (
      <SearchSelect id={id} disabled={disabled} ariaDescribedBy={describedBy} testId={common["data-testid"]}
                    options={opts.map((o) => ({ id: o, label: o }))} value={value ?? ""} onChange={(v) => onChange(v || "")}
                    placeholder="— Select —" emptyLabel="Not on the list. Add it in Master Data → Lists" />
    );
  } else if (field.options?.length || field.type === "select") {
    // Choices come from the form or from Master Data (lead sources, divisions…); a value an older record holds that
    // is no longer on the list stays shown, so editing that record never silently blanks it.
    const opts = field.options || [];
    const choices = value && !opts.includes(value) ? [...opts, value] : opts;
    control = (
      <select {...common} value={value ?? ""} onChange={(e) => onChange(e.target.value)} className={`${base} ${border}`}>
        <option value="">— Select —</option>
        {choices.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    );
  } else if (field.type === "phone" && onCodeChange) {
    // The main phone number carries its country code (lib/forms.js keeps `phone_country_code` beside it).
    control = <PhoneField id={id} value={value} code={code} onChange={onChange} onCodeChange={onCodeChange} disabled={disabled}
                          invalid={!!error} describedBy={describedBy} testId={common["data-testid"]} />;
  } else if (field.type === "textarea") {
    control = <textarea {...common} rows={3} value={value ?? ""} maxLength={field.max_length || undefined} onChange={(e) => onChange(e.target.value)} className={`${base} ${border}`} />;
  } else {
    const type = { number: "number", date: "date", email: "email", phone: "tel" }[field.type] || "text";
    control = <input {...common} type={type} inputMode={field.type === "phone" ? "tel" : undefined} min={field.min ?? undefined} max={field.max ?? undefined}
                     maxLength={field.max_length || undefined} value={value ?? ""} onChange={(e) => onChange(e.target.value)} className={`${base} ${border}`} />;
  }
  const required = field.required || !!field.required_if;
  return (
    <div className={field.type === "textarea" ? "col-span-2" : ""}>
      {field.type === "boolean" ? (
        <label htmlFor={id} className="flex items-center gap-2 text-sm">{control}<span>{field.label}</span></label>
      ) : (
        <>
          <label htmlFor={id} className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">
            {field.label}{required && <span aria-hidden="true"> *</span>}
          </label>
          {control}
        </>
      )}
      {field.help && <p id={`${id}-help`} className="mt-1 text-xs text-[var(--color-text-muted)]">{field.help}</p>}
      {disabled && <p id={`${id}-ro`} className="mt-1 text-xs text-[var(--color-text-muted)]">Read-only{field.readonly ? "" : " for your role"}.</p>}
      {error && <p id={`${id}-err`} role="alert" className="mt-1 text-xs text-[var(--color-danger)]">{error}</p>}
    </div>
  );
}
