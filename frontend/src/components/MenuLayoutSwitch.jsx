import { useEffect } from "react";
import { PanelLeft, PanelTop } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { MENU_SWITCHABLE, adoptAccountLayout, setMenuLayout, useMenuLayout } from "@/lib/menuLayout";

/** Takes the Top / Left menu choice saved on the signed-in person's account (lib/menuLayout.js). Mounted once. */
export function MenuLayoutSync() {
  const { user } = useAuth();
  const saved = user?.ui_prefs?.menu_layout;
  useEffect(() => { if (user) adoptAccountLayout(user); }, [user?.id, saved]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

/** "Menu: Top | Left" in the account menu of both layouts. Switching redraws the page around the same screen. */
export default function MenuLayoutSwitch({ onDone }) {
  const layout = useMenuLayout();
  if (!MENU_SWITCHABLE) return null;
  const choose = (v) => { setMenuLayout(v); onDone?.(); };
  const opt = (v, label, Icon) => (
    <button type="button" role="radio" aria-checked={layout === v} onClick={() => choose(v)} data-testid={`menu-layout-${v}`}
            className={`flex-1 inline-flex items-center justify-center gap-1.5 min-h-[34px] px-2 rounded-[var(--radius-md)] text-xs font-semibold
              focus-visible:outline-2 focus-visible:outline-[var(--color-primary)]
              ${layout === v ? "bg-[var(--color-surface)] text-[var(--color-primary-hover)] shadow-sm" : "text-[var(--color-text-muted)] hover:text-[var(--color-text)]"}`}>
      <Icon size={14} aria-hidden="true" /> {label}
    </button>
  );
  return (
    <div className="px-4 py-2 border-b border-[var(--color-border)]" data-testid="menu-layout-switch">
      <div className="text-xs text-[var(--color-text-muted)] mb-1.5" id="menu-layout-label">Menu</div>
      <div role="radiogroup" aria-labelledby="menu-layout-label" className="flex gap-1 p-0.5 rounded-[var(--radius-md)] bg-[var(--color-surface-muted)]">
        {opt("top", "Top", PanelTop)}
        {opt("left", "Left", PanelLeft)}
      </div>
    </div>
  );
}
