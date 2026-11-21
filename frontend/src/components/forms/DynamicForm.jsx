import { groupBySection, shownFields } from "@/lib/forms";
import FieldInput from "@/components/forms/FieldInput";
import { countryCodeKey } from "@/lib/phone";
import { hasCountryCode, hasReferenceLink } from "@/lib/forms";

/** Renders a configured form: sections, in order, two columns on wider screens and one on a phone. */
export default function DynamicForm({ fields, sections, values, onChange, errors = {} }) {
  const groups = groupBySection(shownFields(fields, values), sections);
  return (
    <div className="space-y-5">
      {groups.map((g) => (
        <fieldset key={g.id} className="min-w-0">
          {g.label && groups.length > 1 && <legend className="font-heading text-sm font-semibold text-[var(--color-navy)] mb-2">{g.label}</legend>}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {g.fields.map((f) => (
              <FieldInput key={f.key} field={f} value={values[f.key]} error={errors[f.key]} onChange={(v) => onChange(f.key, v)}
                          {...(hasCountryCode(f) ? { code: values[countryCodeKey(f.key)], onCodeChange: (c) => onChange(countryCodeKey(f.key), c) } : {})}
                          {...(hasReferenceLink(f) ? { link: { reference_type: values.reference_type, reference_id: values.reference_id },
                                                       onLinkChange: (v) => { onChange("reference_type", v.reference_type); onChange("reference_id", v.reference_id); } } : {})} />
            ))}
          </div>
        </fieldset>
      ))}
    </div>
  );
}
