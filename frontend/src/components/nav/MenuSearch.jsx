import { useId, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Clock, CornerDownLeft, LayoutDashboard, Search, X } from "lucide-react";
import { recentPages, searchMenu } from "@/lib/menuSearch";

/** "Search menu" box: type part of a page's name (or a word people use for it, e.g. "GRN", "salary", "e-way") and open it
 * with Enter or a tap. Empty and focused, it lists the pages you opened last. `groups` are the menu's own sections, so it
 * only ever offers pages this person may open. `onQuery` lets the sidebar swap its sections for the hits while typing. */
export default function MenuSearch({ groups, onNavigate, autoFocus = false, onQuery, showRecent = true, testid = "menu-search", className = "" }) {
  const [term, setTerm] = useState("");
  const [focused, setFocused] = useState(autoFocus);
  const [active, setActive] = useState(0);
  const nav = useNavigate();
  const listId = useId();

  const typing = term.trim().length >= 2;
  const hits = useMemo(() => (typing ? searchMenu(groups, term, 8) : []), [groups, term, typing]);
  // Read on focus/each render: a visit recorded a moment ago shows next time the box opens.
  const recent = !typing && showRecent && focused ? recentPages(groups) : [];
  const rows = typing ? hits : recent;

  const set = (v) => { setTerm(v); setActive(0); onQuery?.(v); };
  const go = (item) => {
    if (!item) return;
    set("");
    onNavigate?.(item);
    nav(item.to);
  };
  const onKey = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, Math.max(rows.length - 1, 0))); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
    else if (e.key === "Enter") { e.preventDefault(); go(rows[active]); }
    else if (e.key === "Escape" && term) { e.preventDefault(); e.stopPropagation(); set(""); }
  };

  return (
    <div className={className} data-testid={testid}>
      <div className="relative">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)] pointer-events-none" aria-hidden="true" />
        <input type="search" value={term} onChange={(e) => set(e.target.value)} onKeyDown={onKey} autoFocus={autoFocus}
               onFocus={() => setFocused(true)} onBlur={() => setTimeout(() => setFocused(false), 150)}
               placeholder="Search menu" aria-label="Search menu" role="combobox" aria-expanded={rows.length > 0} aria-controls={listId}
               aria-activedescendant={rows[active] ? `${listId}-${rows[active].id}` : undefined} autoComplete="off" spellCheck={false}
               data-testid={`${testid}-input`}
               className="w-full min-h-[40px] pl-9 pr-9 rounded-[var(--radius-md)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] text-sm text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:bg-[var(--color-surface)] focus:outline-none focus:border-[var(--color-primary)] [&::-webkit-search-cancel-button]:hidden" />
        {term && (
          <button type="button" onClick={() => set("")} aria-label="Clear menu search"
                  className="absolute right-1 top-1/2 -translate-y-1/2 w-8 h-8 inline-flex items-center justify-center rounded text-[var(--color-text-muted)] hover:text-[var(--color-text)]"><X size={14} /></button>
        )}
      </div>
      {(rows.length > 0 || typing) && (
        <div className="mt-2">
          {!typing && <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] flex items-center gap-1"><Clock size={11} aria-hidden="true" /> Recent</div>}
          <ul id={listId} role="listbox" aria-label={typing ? "Matching pages" : "Recent pages"} className="space-y-0.5" data-testid={`${testid}-results`}>
            {rows.map((item, i) => {
              const Icon = item.icon || LayoutDashboard;
              return (
                <li key={item.id} id={`${listId}-${item.id}`} role="option" aria-selected={i === active}>
                  <Link to={item.to} onMouseDown={(e) => e.preventDefault()} onClick={() => { set(""); onNavigate?.(item); }}
                        onMouseEnter={() => setActive(i)} data-testid={`${testid}-hit-${item.id}`}
                        className={`flex items-center gap-3 rounded-[var(--radius-md)] px-3 min-h-[40px] text-sm ${i === active ? "bg-[var(--color-primary-soft)] text-[var(--color-primary-hover)]" : "text-[var(--color-text)] hover:bg-[var(--color-surface-muted)]"}`}>
                    <Icon size={16} className="shrink-0" aria-hidden="true" />
                    <span className="flex-1 min-w-0">
                      <span className="block truncate font-medium">{item.label}</span>
                      {item.group && <span className="block truncate text-[11px] text-[var(--color-text-muted)]">{item.group}</span>}
                    </span>
                    {i === active && <CornerDownLeft size={13} className="shrink-0 opacity-60" aria-hidden="true" />}
                  </Link>
                </li>
              );
            })}
          </ul>
          {typing && !rows.length && <p className="px-3 py-2 text-sm text-[var(--color-text-muted)]" data-testid={`${testid}-empty`}>No page called “{term.trim()}”. Try another word.</p>}
        </div>
      )}
    </div>
  );
}
