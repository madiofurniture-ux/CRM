import { useState } from "react";
import { toast } from "sonner";
import { Check } from "lucide-react";
import { formatApiError } from "@/lib/api";
import { SKINS, SKINS_ENABLED, setCompanySkin, useCompanySkin, useSkin } from "@/lib/skin";
import { SkinSwatch } from "@/components/SkinSwitch";

/** Business Settings: the company's look (docs/THEMES.md), for an admin. Everyone who hasn't picked a look of their
 * own in the account menu sees it. Saved on its own (PUT /settings/ui-skin). */
export default function CompanySkinSettings() {
  const company = useCompanySkin();
  const shown = useSkin();
  const [saving, setSaving] = useState(null);
  if (!SKINS_ENABLED) return null;
  const current = company || shown;

  const pick = async (id) => {
    if (saving || id === current) return;
    setSaving(id);
    try {
      await setCompanySkin(id);
      toast.success(`Company look set to ${SKINS.find((s) => s.id === id)?.name}`);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setSaving(null); }
  };

  return (
    <div className="bg-[var(--surface)] border border-[var(--color-border)] rounded-2xl p-5 space-y-4" data-testid="company-skin-settings">
      <div>
        <div className="font-heading font-semibold text-sm">Company look</div>
        <p className="text-xs text-[var(--ink-3)] mt-1">
          The colours, fonts and corners everyone sees. Each person can still pick their own look from their account
          menu; this is what they see until they do. Logos stay as they are.
        </p>
      </div>
      <div role="radiogroup" aria-label="Company look" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
        {SKINS.map((s) => {
          const on = s.id === current;
          return (
            <button key={s.id} type="button" role="radio" aria-checked={on} onClick={() => pick(s.id)} disabled={!!saving}
                    data-testid={`company-skin-${s.id}`}
                    className={`flex items-center gap-3 p-3 rounded-[var(--radius-md)] border text-left disabled:opacity-60
                      focus-visible:outline-2 focus-visible:outline-[var(--color-primary)]
                      ${on ? "border-[var(--color-primary)] bg-[var(--color-primary-soft)]" : "border-[var(--color-border)] hover:bg-[var(--color-surface-muted)]"}`}>
              <SkinSwatch id={s.id} size={28} />
              <span className="flex-1 min-w-0">
                <span className="block text-sm font-semibold text-[var(--color-text)]">{s.name}{saving === s.id ? " · saving…" : ""}</span>
                <span className="block text-xs text-[var(--color-text-muted)] truncate">{s.note} · {s.fonts}</span>
              </span>
              {on && <Check size={16} aria-hidden="true" className="text-[var(--color-primary)] shrink-0" />}
            </button>
          );
        })}
      </div>
    </div>
  );
}
