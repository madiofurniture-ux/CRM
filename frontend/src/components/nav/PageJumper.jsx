import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import useDialogFocus from "@/components/ui/useDialogFocus";
import MenuSearch from "@/components/nav/MenuSearch";
import { navItemForPath } from "@/lib/apps";
import { OPEN_JUMPER_EVENT, isTyping, recordVisit } from "@/lib/menuSearch";

/** "Go to a page" box over any screen: press "/" (when not typing in a field) or use a "Search menu" button. Mounted once by
 * each shell with that shell's own menu groups; it also remembers each page opened, for the Recent list. */
export default function PageJumper({ groups }) {
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  const ref = useDialogFocus(open, () => setOpen(false));

  useEffect(() => { recordVisit(navItemForPath(pathname)?.id); setOpen(false); }, [pathname]);
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target)) return;
      e.preventDefault();
      setOpen(true);
    };
    const onOpen = () => setOpen(true);
    document.addEventListener("keydown", onKey);
    window.addEventListener(OPEN_JUMPER_EVENT, onOpen);
    return () => { document.removeEventListener("keydown", onKey); window.removeEventListener(OPEN_JUMPER_EVENT, onOpen); };
  }, []);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[80] flex items-start justify-center p-3 pt-[12vh]" role="dialog" aria-modal="true" aria-label="Go to a page" data-testid="page-jumper">
      <button type="button" className="absolute inset-0 bg-black/40" aria-label="Close" tabIndex={-1} onClick={() => setOpen(false)} />
      <div ref={ref} className="relative w-full max-w-lg max-h-[70vh] overflow-y-auto rounded-[var(--radius-lg)] bg-[var(--color-surface)] border border-[var(--color-border)] shadow-[var(--shadow-pop)] p-3">
        <MenuSearch groups={groups} autoFocus onNavigate={() => setOpen(false)} testid="page-jumper-search" />
        <p className="mt-2 px-1 text-[11px] text-[var(--color-text-muted)]">Tip: press <kbd className="px-1 rounded border border-[var(--color-border)]">/</kbd> on any screen to open this, <kbd className="px-1 rounded border border-[var(--color-border)]">↑</kbd><kbd className="px-1 rounded border border-[var(--color-border)]">↓</kbd> to pick, Enter to open.</p>
      </div>
    </div>
  );
}
