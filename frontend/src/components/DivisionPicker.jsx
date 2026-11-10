import { Check, Star } from "lucide-react";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { useAuth } from "@/context/AuthContext";

/**
 * Pick one or more divisions a customer wants (MAP, Furniture, Doors & Windows…), in order: the first is the main one
 * (`division` on the record), the rest ride along in `divisions`. Tap to add or remove; the star makes another
 * picked one the main. `value` is the list of division slugs.
 */
export default function DivisionPicker({ value = [], onChange, testId = "division-picker" }) {
  const { divisions: all } = useTenantConfig();
  const { allowedDivisions } = useAuth();
  const picked = (value || []).filter(Boolean);
  // A Role limited to some divisions is offered those (and whatever the record already has).
  const divisions = allowedDivisions ? all.filter((d) => allowedDivisions.includes(d.slug) || picked.includes(d.slug)) : all;
  const toggle = (slug) => onChange(picked.includes(slug) ? picked.filter((d) => d !== slug) : [...picked, slug]);
  const makeMain = (slug) => onChange([slug, ...picked.filter((d) => d !== slug)]);
  return (
    <div data-testid={testId}>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Divisions">
        {divisions.map((d) => {
          const on = picked.includes(d.slug);
          const main = picked[0] === d.slug;
          return (
            <span key={d.id} className={`inline-flex items-center rounded-full border text-sm ${on
              ? "border-[var(--color-primary,#2563eb)] bg-[var(--color-primary-soft,#eff6ff)] text-[var(--color-primary,#2563eb)]"
              : "border-[var(--color-border,#e2e8f0)] bg-white text-[var(--color-text,#0f172a)]"}`}>
              <button type="button" onClick={() => toggle(d.slug)} aria-pressed={on} title={d.name}
                className="inline-flex items-center gap-1 pl-3 pr-2 py-1.5" data-testid={`${testId}-${d.slug}`}>
                {on && <Check size={13} aria-hidden="true" />}{d.slug}
                {main && picked.length > 1 && <span className="text-[10px] font-semibold uppercase ml-0.5">main</span>}
              </button>
              {on && !main && (
                <button type="button" onClick={() => makeMain(d.slug)} aria-label={`Make ${d.slug} the main division`}
                  title="Make this the main division" className="pr-2 py-1.5 opacity-60 hover:opacity-100">
                  <Star size={13} />
                </button>
              )}
            </span>
          );
        })}
      </div>
      <p className="text-[11px] text-[var(--color-text-muted,#64748b)] mt-1">
        Tap every division the customer is interested in. {picked.length > 1 ? "The first is the main one (★ to change)." : ""}
      </p>
    </div>
  );
}

/** The divisions a visitor or lead wants, from the list or, for older records, the single division. */
export const divisionsOf = (r) => ((r?.divisions || []).length ? r.divisions : r?.division ? [r.division] : []);
