import { useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { ChevronDown, LayoutDashboard, MoreHorizontal, Plus, Search } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { navItemForPath } from "@/lib/apps";
import { FOLDED_BY_DEFAULT, buildSections, makeVisible, sectionOf } from "@/lib/navModel";
import MenuSearch from "@/components/nav/MenuSearch";
import { openPageJumper } from "@/lib/menuSearch";
import { myRegulars, splitEveryday } from "@/lib/menuUse";

// v2: the sections were reordered by daily use; weekly ones (reports, people, setup) start folded.
const OPEN_KEY = "madio.nav.closed.v2";
const readClosed = () => {
  try {
    const saved = window.localStorage.getItem(OPEN_KEY);
    return saved === null ? [...FOLDED_BY_DEFAULT] : JSON.parse(saved);
  } catch { return [...FOLDED_BY_DEFAULT]; }
};
const writeClosed = (v) => { try { window.localStorage.setItem(OPEN_KEY, JSON.stringify(v)); } catch { /* a per-browser convenience only */ } };
// Sections whose "More" list the person opened (rarely used pages; lib/menuUse.js decides which).
const MORE_KEY = "madio.nav.more";
const readMore = () => { try { const v = JSON.parse(window.localStorage.getItem(MORE_KEY) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; } };
const writeMore = (v) => { try { window.localStorage.setItem(MORE_KEY, JSON.stringify(v)); } catch { /* a per-browser convenience only */ } };

/** Grouped left navigation. `collapsed` shows icons only (labels become tooltips); a group can be folded, the group of the
 * page you are on never stays folded. Only pages the person may open are listed (same rule as every other shell). */
export default function ModernSidebar({ collapsed = false, onNavigate, brand }) {
  const { pathname } = useLocation();
  const { user, canAccess, canOpen, canDo, canSeeCost } = useAuth();
  const [closed, setClosed] = useState(readClosed);
  const [query, setQuery] = useState("");
  const sections = useMemo(() => buildSections(makeVisible({ user, canAccess, canOpen, canSeeCost })), [user, canAccess, canOpen, canSeeCost]);
  const current = navItemForPath(pathname);
  const currentSection = current ? sectionOf(current) : "";
  const [moreOpen, setMoreOpen] = useState(readMore);
  // Re-read the person's own regular pages as they move around (recordVisit notes each page they open).
  const regulars = useMemo(() => myRegulars(), [pathname]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { writeClosed(closed); }, [closed]);
  useEffect(() => { writeMore(moreOpen); }, [moreOpen]);
  const toggleMore = (id) => setMoreOpen((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));
  const canQuickAdd = Boolean(canDo?.("leads", "create"));          // the same right the Leads page needs to add one
  const toggle = (id) => setClosed((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));

  return (
    <nav aria-label="Main" className={`h-full flex flex-col bg-[var(--color-surface)] border-r border-[var(--color-border)] transition-[width] duration-200 ${collapsed ? "w-[68px]" : "w-64"}`} data-testid="modern-sidebar">
      {brand}
      {canQuickAdd && (
        <div className={`px-2 pt-3 ${collapsed ? "flex justify-center" : ""}`}>
          <Link to="/leads?quick=1" onClick={onNavigate} data-testid="modern-quick-add-lead" title={collapsed ? "Quick add lead" : undefined}
                aria-label={collapsed ? "Quick add lead" : undefined}
                className={`flex items-center justify-center gap-2 rounded-[var(--radius-md)] bg-[var(--color-primary)] text-white font-semibold text-sm min-h-[40px] hover:bg-[var(--color-primary-hover)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-primary)] ${collapsed ? "w-10" : "w-full px-3"}`}>
            <Plus size={16} aria-hidden="true" />{!collapsed && "Quick add lead"}
          </Link>
        </div>
      )}
      {/* Menu search: find a page by name or by a word people use for it; while typing, the hits take the sections' place. */}
      {collapsed ? (
        <div className="px-2 pt-3 flex justify-center">
          <button type="button" onClick={openPageJumper} title="Search menu (/)" aria-label="Search menu" data-testid="modern-menu-search-open"
                  className="inline-flex items-center justify-center w-10 h-10 rounded-[var(--radius-md)] text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)] focus-visible:outline-2 focus-visible:outline-[var(--color-primary)]"><Search size={18} aria-hidden="true" /></button>
        </div>
      ) : (
        <MenuSearch groups={sections} onNavigate={onNavigate} onQuery={setQuery} testid="modern-menu-search" className="px-2 pt-3" />
      )}
      <div className={`flex-1 overflow-y-auto overflow-x-hidden py-3 px-2 space-y-1 ${!collapsed && query.trim().length >= 2 ? "hidden" : ""}`}>
        {sections.map((section) => {
          const folded = !collapsed && closed.includes(section.id) && section.id !== currentSection;
          const panel = `nav-${section.id}`;
          // Everyday pages first; the rest wait under "More" (still found by the search above).
          const { main, more } = splitEveryday(section.items, { regulars, currentId: current?.id });
          const showMore = more.length > 0 && moreOpen.includes(section.id);
          return (
            <div key={section.id} className="pb-1">
              {collapsed ? <div className="mx-3 my-2 border-t border-[var(--color-border)] first:hidden" role="presentation" /> : (
                <button type="button" onClick={() => toggle(section.id)} aria-expanded={!folded} aria-controls={panel}
                        className="touch-target w-full flex items-center gap-2 justify-between px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] hover:text-[var(--color-text)] rounded text-left">
                  {/* flex-1 min-w-0 + text-left: a label long enough to wrap (e.g. "Architect Studio &
                      Catalogue") otherwise inherits the browser's default centered button text-align,
                      which is invisible on every one-line label and only shows up as mis-centered wrapped
                      text here. */}
                  <span className={`flex-1 min-w-0 text-left ${section.id === currentSection ? "text-[var(--color-primary-hover)]" : ""}`} data-current-section={section.id === currentSection ? section.id : undefined}>{section.label}</span>
                  <ChevronDown size={14} className={`shrink-0 transition-transform ${folded ? "-rotate-90" : ""}`} aria-hidden="true" />
                </button>
              )}
              <ul id={panel} hidden={folded} className="space-y-0.5">
                {(showMore ? section.items : main).map((item) => {
                  const Icon = item.icon || LayoutDashboard;
                  const active = current?.id === item.id;
                  return (
                    <li key={item.id}>
                      <Link to={item.to} onClick={onNavigate} title={collapsed ? item.label : undefined} aria-current={active ? "page" : undefined}
                            aria-label={collapsed ? item.label : undefined} data-testid={`modern-nav-${item.id}`}
                            className={`touch-target group relative flex items-center gap-3 rounded-[var(--radius-md)] px-3 min-h-[40px] text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-[var(--color-primary)] ${collapsed ? "justify-center" : ""} ${
                              active ? "bg-[var(--color-primary-soft)] text-[var(--color-primary-hover)]"
                                : "text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)]"}`}>
                        {active && <span className="absolute left-0 top-2 bottom-2 w-[3px] rounded-r bg-[var(--color-primary)]" aria-hidden="true" />}
                        <Icon size={18} strokeWidth={active ? 2.25 : 1.75} className="shrink-0" aria-hidden="true" />
                        {!collapsed && <span className="truncate">{item.label}</span>}
                      </Link>
                    </li>
                  );
                })}
                {more.length > 0 && !collapsed && (
                  <li>
                    <button type="button" onClick={() => toggleMore(section.id)} aria-expanded={showMore} data-testid={`modern-nav-more-${section.id}`}
                            className="touch-target w-full flex items-center gap-3 rounded-[var(--radius-md)] px-3 min-h-[36px] text-xs font-medium text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)] text-left focus-visible:outline-2 focus-visible:outline-[var(--color-primary)]">
                      <MoreHorizontal size={16} className="shrink-0" aria-hidden="true" />
                      <span className="flex-1">{showMore ? "Fewer" : `More (${more.length})`}</span>
                    </button>
                  </li>
                )}
              </ul>
            </div>
          );
        })}
      </div>
    </nav>
  );
}
