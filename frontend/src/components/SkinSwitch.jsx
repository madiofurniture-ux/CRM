import { useEffect } from "react";
import { Check } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { SKINS, SKINS_ENABLED, adoptCompanySkin, adoptPersonalSkin, setPersonalSkin, skinInfo, useCompanySkin, usePersonalSkin, useSkin } from "@/lib/skin";

/** Takes the signed-in person's own look and the company's look (lib/skin.js). Mounted once, inside the
 * TenantConfigProvider. */
export function SkinSync() {
  const { user } = useAuth();
  const { uiSkin } = useTenantConfig();
  const personal = user?.ui_prefs?.skin || null;
  useEffect(() => { if (user) adoptPersonalSkin(personal); }, [user?.id, personal]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (uiSkin) adoptCompanySkin(uiSkin); }, [uiSkin]);
  return null;
}

/** A look's three colours as a small round chip. */
export function SkinSwatch({ id, size = 18 }) {
  const [bg, brand, surface] = skinInfo(id).swatch;
  return (
    <span aria-hidden="true" className="inline-block shrink-0 rounded-full border border-[var(--color-border-strong,#c9c9c9)]"
          style={{ width: size, height: size, background: `conic-gradient(${brand} 0 50%, ${surface} 50% 75%, ${bg} 75% 100%)` }} />
  );
}

/** "Look" in the account menu of both layouts: the company's look, or one of your own. Saved on your account. */
export default function SkinSwitch() {
  const shown = useSkin();
  const personal = usePersonalSkin();
  const company = useCompanySkin();
  if (!SKINS_ENABLED) return null;
  const opt = (value, label, swatchId) => {
    const on = (personal || null) === value;
    return (
      <button key={value || "company"} type="button" role="radio" aria-checked={on} onClick={() => setPersonalSkin(value)}
              data-testid={`skin-${value || "company"}`}
              className={`flex items-center gap-2 min-h-[34px] px-2 rounded-[var(--radius-sm)] text-xs text-left
                focus-visible:outline-2 focus-visible:outline-[var(--color-primary)]
                ${on ? "bg-[var(--color-primary-soft)] text-[var(--color-text)] font-semibold" : "text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)]"}`}>
        <SkinSwatch id={swatchId} />
        <span className="flex-1 min-w-0 truncate">{label}</span>
        {on && <Check size={13} aria-hidden="true" className="text-[var(--color-primary)]" />}
      </button>
    );
  };
  const companyId = company || shown;
  return (
    <div className="px-4 py-2 border-b border-[var(--color-border)]" data-testid="skin-switch">
      <div className="text-xs text-[var(--color-text-muted)] mb-1.5" id="skin-label">Look</div>
      <div role="radiogroup" aria-labelledby="skin-label" className="grid grid-cols-2 gap-1">
        <div className="col-span-2">{opt(null, `Company look (${skinInfo(companyId).name})`, companyId)}</div>
        {SKINS.map((s) => opt(s.id, s.name, s.id))}
      </div>
    </div>
  );
}
