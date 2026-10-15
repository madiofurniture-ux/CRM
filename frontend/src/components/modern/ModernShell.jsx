import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import ModernSidebar from "@/components/modern/ModernSidebar";
import ModernTopbar from "@/components/modern/ModernTopbar";
import SubscriptionBanner from "@/components/SubscriptionBanner";
import { X } from "lucide-react";
import useDialogFocus from "@/components/ui/useDialogFocus";

const KEY = "madio.nav.collapsed";
const read = () => { try { return window.localStorage.getItem(KEY) === "1"; } catch { return false; } };

/** The modern shell (App.js already renders the page's "Skip to main content" link): a top bar over a collapsible grouped sidebar (a drawer on phones) and the page. The collapsed state is
 * remembered per browser. */
export default function ModernShell({ children }) {
  const [collapsed, setCollapsed] = useState(read);
  const [drawer, setDrawer] = useState(false);
  const { pathname } = useLocation();
  const drawerRef = useDialogFocus(drawer, () => setDrawer(false));

  useEffect(() => { try { window.localStorage.setItem(KEY, collapsed ? "1" : "0"); } catch { /* optional */ } }, [collapsed]);
  useEffect(() => setDrawer(false), [pathname]);

  return (
    <div className="min-h-screen flex flex-col bg-[var(--color-bg)]" data-testid="modern-shell">
      <ModernTopbar collapsed={collapsed} onToggle={() => setCollapsed((v) => !v)} onOpenMobile={() => setDrawer(true)} />
      <div className="flex-1 flex min-h-0">
        <div className="hidden md:block shrink-0 sticky top-14 h-[calc(100vh-3.5rem)]"><ModernSidebar collapsed={collapsed} /></div>
        {drawer && (
          <div className="md:hidden fixed inset-0 z-50 flex" role="dialog" aria-modal="true" aria-label="Navigation">
            <button type="button" className="absolute inset-0 bg-black/40" aria-label="Close navigation" onClick={() => setDrawer(false)} tabIndex={-1} />
            <div ref={drawerRef} className="relative z-10 h-full max-w-[85vw] shadow-[var(--shadow-pop)]"><ModernSidebar onNavigate={() => setDrawer(false)} brand={(
              <div className="flex items-center justify-between px-4 h-14 border-b border-[var(--color-border)] shrink-0">
                <span className="font-heading font-bold text-[var(--color-navy)]">Menu</span>
                <button type="button" onClick={() => setDrawer(false)} aria-label="Close navigation" className="inline-flex items-center justify-center w-10 h-10 -mr-2 rounded-[var(--radius-md)] hover:bg-[var(--color-surface-muted)]"><X size={19} /></button>
              </div>
            )} /></div>
          </div>
        )}
        <main id="main-content" tabIndex={-1} className="flex-1 min-w-0 outline-none overflow-x-hidden"><SubscriptionBanner />{children}</main>
      </div>
    </div>
  );
}
