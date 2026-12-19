import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ChevronDown, LogOut, Search, X, Grip, Settings2 } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import {
  APPS, NAV_BY_ID, OBJECT_COLOR, PAGE_MOUNTED_GROUPS, activeTabId, appForPage, groupOf, launcherSections, matchPages,
  navItemForPath, splitTabs, tabsFor,
} from "@/lib/apps";
import { ITEM_FLAG } from "@/lib/navModel";
import SectionTabs from "@/components/SectionTabs";
import GlobalSearch from "@/components/lightning/GlobalSearch";
import ReminderCenter from "@/components/lightning/ReminderCenter";
import AskMadio from "@/components/AskMadio";
import TeamPanel from "@/components/team/TeamPanel";
import OrgSwitcher from "@/components/OrgSwitcher";
import MenuLayoutSwitch from "@/components/MenuLayoutSwitch";
import SkinSwitch from "@/components/SkinSwitch";
import MobileTabBar, { showsTabBar } from "@/components/modern/MobileTabBar";
import PageJumper from "@/components/nav/PageJumper";
import { myRegulars, splitEveryday } from "@/lib/menuUse";

// Same reversible module gating as the sidebar shell (lib/navModel.js ITEM_FLAG, from featureFlags.js).
const APP_KEY = "madio.app";

export function ObjectTile({ id, size = 32, icon: IconOverride }) {
  const item = NAV_BY_ID[id];
  const Icon = IconOverride || item?.icon;
  return (
    <span className="lx-tile" style={{ background: OBJECT_COLOR[id] || "#5867E8", width: size, height: size }} aria-hidden="true">
      {Icon && <Icon size={Math.round(size * 0.55)} strokeWidth={2} />}
    </span>
  );
}

/** Salesforce Lightning-style chrome: global header (search, reminders,
 * profile), then the app bar (App Launcher, app name, the app's tabs). */
export default function LightningShell({ children }) {
  const { user, tenant, logout, canAccess, canOpen, canSeeCost } = useAuth();
  const { pathname } = useLocation();
  const nav = useNavigate();
  const [launcher, setLauncher] = useState(false);
  const [profile, setProfile] = useState(false);
  const [mobileSearch, setMobileSearch] = useState(false);
  const profileRef = useRef(null);

  const visible = (id) => {
    const item = NAV_BY_ID[id];
    if (!item) return false;
    if (id in ITEM_FLAG && !ITEM_FLAG[id]) return false;
    if (item.adminOnly && user?.role !== "admin") return false;
    if (item.costOnly && !canSeeCost) return false;
    return (canOpen ? canOpen(item) : canAccess(item.perm || item.id));
  };
  const apps = useMemo(() => APPS.map((a) => ({ ...a, items: tabsFor(a, visible).map((id) => NAV_BY_ID[id]) }))
    .filter((a) => a.items.length), [user]); // eslint-disable-line react-hooks/exhaustive-deps
  // Every page the person can open, grouped by app (tabs and the pages on their strips): the launcher and the
  // page matches in the header search.
  const sections = useMemo(() => launcherSections(APPS, visible)
    .map((sec) => ({ app: apps.find((a) => a.id === sec.app.id) || sec.app, items: sec.ids.map((id) => NAV_BY_ID[id]) })),
  [apps]); // eslint-disable-line react-hooks/exhaustive-deps
  const pages = useMemo(() => sections.flatMap((sec) => sec.items), [sections]);
  const jumpGroups = useMemo(() => sections.map((sec) => ({ label: sec.app.label, items: sec.items })), [sections]);

  const current = navItemForPath(pathname);
  // The app stays what the person chose while its tabs cover this page;
  // otherwise it follows the page.
  const [appId, setAppId] = useState(() => { try { return window.localStorage.getItem(APP_KEY) || ""; } catch { return ""; } });
  const app = useMemo(() => appForPage(apps, appId, current?.id), [apps, appId, current]);
  const chooseApp = (a) => {
    setAppId(a.id);
    try { window.localStorage.setItem(APP_KEY, a.id); } catch { /* per-browser convenience only */ }
    setLauncher(false);
    nav(a.items?.[0]?.to || "/");
  };

  useEffect(() => {
    const onDoc = (e) => { if (profileRef.current && !profileRef.current.contains(e.target)) setProfile(false); };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);

  const strip = groupOf(current?.id);
  const shellStrip = strip && !PAGE_MOUNTED_GROUPS.includes(strip) ? strip : null;

  const initials = (user?.name || "?").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();

  return (
    <div className={`min-h-screen min-h-[100dvh] flex flex-col bg-[var(--color-bg)] ${showsTabBar(pathname) ? "has-mobile-tabbar" : ""}`} data-testid="lightning-shell">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[90] lx-btn">Skip to content</a>
      <header className="lx-header" data-testid="lx-header">
        <div className="lx-divisions" aria-hidden="true"><span /><span /><span /></div>
        <div className="flex items-center gap-3 px-3 sm:px-4 h-14">
          <Link to="/" className="flex items-center gap-2 shrink-0" aria-label={`${tenant?.name || "MADIO"} home`}>
            <span className="lx-mark">{(tenant?.name || "M").slice(0, 1).toUpperCase()}</span>
            <span className="hidden lg:block font-heading font-bold text-[15px] tracking-tight">{tenant?.name || "MADIO"}</span>
          </Link>
          <OrgSwitcher />
          <div className="flex-1 flex justify-center min-w-0">
            <div className="hidden sm:flex w-full justify-center"><GlobalSearch pages={pages} /></div>
          </div>
          <button type="button" className="sm:hidden lx-icon-btn" aria-label="Search" onClick={() => setMobileSearch(true)} data-testid="mobile-search-btn"><Search size={18} /></button>
          <TeamPanel />
          <AskMadio />
          <ReminderCenter />
          <div className="relative" ref={profileRef}>
            <button type="button" onClick={() => setProfile((p) => !p)} aria-expanded={profile} aria-label={`Account: ${user?.name || ""}`}
                    className="lx-avatar" data-testid="lx-profile">{initials}</button>
            {profile && (
              <div className="absolute right-0 mt-2 w-60 bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] shadow-xl z-50 py-1">
                <div className="px-4 py-3 border-b border-[var(--color-border)]">
                  <div className="font-semibold text-sm">{user?.name}</div>
                  <div className="text-xs text-[var(--color-text-muted)]">{tenant?.name}</div>
                </div>
                <MenuLayoutSwitch onDone={() => setProfile(false)} />
                <SkinSwitch />
                {user?.role === "admin" && (
                  <Link to="/admin/master-data" onClick={() => setProfile(false)} className="flex items-center gap-2 px-4 py-2 text-sm hover:bg-[var(--color-surface-muted)]">
                    <Settings2 size={15} /> Setup
                  </Link>
                )}
                <button type="button" onClick={logout} className="w-full flex items-center gap-2 px-4 py-2 text-sm hover:bg-[var(--color-surface-muted)]" data-testid="light-logout">
                  <LogOut size={15} /> Log out
                </button>
              </div>
            )}
          </div>
        </div>

        {mobileSearch && (
          <div className="sm:hidden absolute inset-x-0 top-0 z-50 bg-[var(--color-surface)] p-3 flex gap-2 shadow-lg">
            <GlobalSearch pages={pages} autoFocus onPicked={() => setMobileSearch(false)} />
            <button type="button" className="lx-icon-btn" aria-label="Close search" onClick={() => setMobileSearch(false)}><X size={18} /></button>
          </div>
        )}
        <nav className="lx-appbar" aria-label="App navigation">
          <button type="button" onClick={() => setLauncher(true)} className="lx-launcher" aria-label="App Launcher" data-testid="app-launcher">
            <Grip size={18} />
          </button>
          <span className="lx-appname" data-testid="lx-app-name">{app?.label}</span>
          <AppTabs items={app?.items || []} currentId={activeTabId(current?.id, app?.items || [])} />
        </nav>
      </header>

      <main id="main-content" tabIndex={-1} className="flex-1 min-w-0 outline-none overflow-x-hidden">
        {/* The strip for groups no page draws itself (lib/apps.js TAB_GROUPS / PAGE_MOUNTED_GROUPS). */}
        {shellStrip && <SectionTabs group={shellStrip} placement="shell" />}
        {children}
      </main>

      {/* Phones and portrait tablets: the person's most-used pages along the bottom, as in the Salesforce and
          Dynamics 365 mobile apps; Menu opens the App Launcher with everything else. */}
      <MobileTabBar onMenu={() => setLauncher(true)} />

      {launcher && <AppLauncher apps={apps} sections={sections} currentId={current?.id} onClose={() => setLauncher(false)} onApp={chooseApp}
                                 onItem={(i) => { setLauncher(false); nav(i.to); }} />}
      <PageJumper groups={jumpGroups} />
    </div>
  );
}

/** The app's tabs; ones that don't fit go under "More". Each tab's real
 * width is measured (from an invisible copy of the row) and the row's
 * width is watched, so as many tabs show as actually fit — at any screen
 * size or browser zoom — and the page you're on always keeps its tab. */
function AppTabs({ items, currentId }) {
  const [moreOpen, setMoreOpen] = useState(false);
  const [widths, setWidths] = useState(null);
  const [avail, setAvail] = useState(0);
  const wrap = useRef(null);
  const measure = useRef(null);
  const moreRef = useRef(null);
  const ids = items.map((i) => i.id).join(",");

  useLayoutEffect(() => {
    const read = () => {
      const el = measure.current;
      if (!el) return;
      const w = {};
      el.querySelectorAll("[data-measure]").forEach((n) => { w[n.dataset.measure] = Math.ceil(n.getBoundingClientRect().width); });
      setWidths(w);
    };
    read();
    let live = true;
    // Web fonts arrive after the first paint and change every width.
    document.fonts?.ready?.then(() => live && read()).catch(() => {});
    return () => { live = false; };
  }, [ids]);

  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el) return undefined;
    const update = () => setAvail(Math.floor(el.clientWidth));
    update();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(update) : null;
    ro?.observe(el);
    window.addEventListener("resize", update);
    return () => { ro?.disconnect(); window.removeEventListener("resize", update); };
  }, []);

  useEffect(() => {
    const onDoc = (e) => { if (moreRef.current && !moreRef.current.contains(e.target)) setMoreOpen(false); };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);
  useEffect(() => { setMoreOpen(false); }, [currentId]);

  // Rarely used tabs always sit under More (lib/menuUse.js); the everyday ones get the row, as many as fit.
  const { shown, extra } = useMemo(() => {
    const { main, more } = splitEveryday(items, { regulars: myRegulars(), currentId });
    const fit = splitTabs(main, widths, avail, currentId);
    return { shown: fit.shown, extra: [...fit.extra, ...more] };
  }, [items, widths, avail, currentId]);
  return (
    <div ref={wrap} className="flex-1 min-w-0 flex items-stretch relative" data-testid="lx-app-tabs">
      <div className="flex items-stretch min-w-0 overflow-hidden">
        {shown.map((i) => (
          <Link key={i.id} to={i.to} className={`lx-tab ${i.id === currentId ? "is-active" : ""}`}
                aria-current={i.id === currentId ? "page" : undefined} data-testid={`light-nav-${i.id}`}>
            {i.label}
          </Link>
        ))}
      </div>
      {extra.length > 0 && (
        <div className="relative flex shrink-0" ref={moreRef}>
          <button type="button" onClick={() => setMoreOpen((o) => !o)} aria-expanded={moreOpen} aria-haspopup="menu"
                  className="lx-tab" data-testid="lx-more">
            More <span className="lx-more-count">{extra.length}</span> <ChevronDown size={14} className="ml-1" />
          </button>
          {moreOpen && (
            <div role="menu" className="absolute right-0 top-full mt-1 w-56 bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] shadow-xl z-50 py-1">
              {extra.map((i) => (
                <Link key={i.id} to={i.to} role="menuitem" onClick={() => setMoreOpen(false)}
                      className="flex items-center gap-2 px-3 py-2 text-sm hover:bg-[var(--color-surface-muted)]" data-testid={`light-nav-${i.id}`}>
                  <ObjectTile id={i.id} size={22} /> {i.label}
                </Link>
              ))}
            </div>
          )}
        </div>
      )}
      {/* Invisible copy of the row: each tab's natural width (bold is allowed for in splitTabs). */}
      <div ref={measure} aria-hidden="true" className="absolute left-0 top-0 flex invisible pointer-events-none h-0 overflow-hidden"
           style={{ width: "max-content" }}>
        {items.map((i) => <span key={i.id} data-measure={i.id} className="lx-tab shrink-0">{i.label}</span>)}
        <span data-measure="__more" className="lx-tab shrink-0">More <span className="lx-more-count">{items.length}</span> <ChevronDown size={14} className="ml-1" /></span>
      </div>
    </div>
  );
}

/** App Launcher: the apps, then every page you can open grouped under its app (strip pages included), searchable.
 * On a phone it fills the screen; the search box doesn't grab focus there, so the keyboard doesn't cover the menu. */
function AppLauncher({ apps, sections, currentId, onClose, onApp, onItem }) {
  const [q, setQ] = useState("");
  const [moreOpen, setMoreOpen] = useState([]);                // sections whose rarely used pages are shown
  const regulars = useMemo(() => myRegulars(), []);
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  const wide = typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(min-width: 640px)").matches : true;
  const term = q.trim().toLowerCase();
  const all = useMemo(() => sections.flatMap((sec) => sec.items), [sections]);
  const hits = term ? matchPages(all, term, 40) : [];
  const shownApps = term ? apps.filter((a) => a.label.toLowerCase().includes(term) || a.blurb.toLowerCase().includes(term)) : apps;
  const pageButton = (i) => (
    <button key={i.id} type="button" onClick={() => onItem(i)} data-testid={`launcher-page-${i.id}`}
            aria-current={i.id === currentId ? "page" : undefined}
            className={`flex items-center gap-2 px-2 py-2.5 sm:py-2 rounded text-sm text-left hover:bg-[var(--color-surface-muted)] ${
              i.id === currentId ? "bg-[var(--color-primary-soft)] font-semibold" : ""}`}>
      <ObjectTile id={i.id} size={24} /> <span className="truncate">{i.label}</span>
    </button>
  );
  return (
    <div className="lx-launcher-wrap fixed inset-0 z-[70] bg-black/40 flex items-start justify-center p-0 sm:p-8" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="App Launcher" onClick={(e) => e.stopPropagation()}
           className="bg-[var(--color-surface)] sm:rounded-[var(--radius-lg)] shadow-2xl w-full max-w-4xl h-[100dvh] sm:h-auto sm:max-h-[88vh] overflow-y-auto" data-testid="app-launcher-panel">
        {/* On a phone the launcher fills the screen and the search drops to its own line, so Close stays in reach. */}
        <div className="sticky top-0 z-10 bg-[var(--color-surface)] flex flex-wrap items-center gap-3 px-4 sm:px-5 py-3 sm:py-4 border-b border-[var(--color-border)]"
             style={{ paddingTop: "max(12px, env(safe-area-inset-top, 0px))" }}>
          <h2 className="font-heading font-bold text-lg whitespace-nowrap">Menu</h2>
          <div className="lx-search order-last sm:order-none basis-full sm:basis-auto flex-1 sm:max-w-sm sm:ml-auto">
            <Search size={15} className="text-[var(--color-text-muted)]" />
            <input autoFocus={wide} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a page, e.g. e-way, GRN, wallet"
                   className="bg-transparent outline-none text-sm flex-1" aria-label="Search apps and pages" data-testid="launcher-search" />
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="lx-icon-btn ml-auto sm:ml-0 w-11 h-11"><X size={20} /></button>
        </div>
        {term ? (
          <section className="p-4 sm:p-5">
            {shownApps.length > 0 && (
              <div className="flex flex-wrap gap-2 mb-3">
                {shownApps.map((a) => (
                  <button key={a.id} type="button" onClick={() => onApp(a)} data-testid={`app-${a.id}`}
                          className="flex items-center gap-2 px-3 py-1.5 rounded-full border border-[var(--color-border)] text-sm hover:border-[var(--color-primary)]">
                    <span className="lx-app-tile !w-5 !h-5 !text-[9px]" style={{ background: a.color }}>{a.label.slice(0, 2)}</span> {a.label}
                  </button>
                ))}
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-1" data-testid="launcher-hits">
              {hits.map(pageButton)}
              {!hits.length && <div className="text-sm text-[var(--color-text-muted)]">No page matches “{q}”.</div>}
            </div>
          </section>
        ) : (
          <div className="p-4 sm:p-5 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {sections.map(({ app: a, items }) => {
              // Everyday pages first; the rest behind "+ n more" (search above still finds every page).
              const { main, more } = splitEveryday(items, { regulars, currentId });
              const open = moreOpen.includes(a.id);
              return (
              <section key={a.id} data-testid={`launcher-section-${a.id}`}>
                <button type="button" onClick={() => onApp(a)} data-testid={`app-${a.id}`}
                        className="w-full flex items-center gap-2 mb-1.5 text-left group">
                  <span className="lx-app-tile !w-7 !h-7 !text-[11px]" style={{ background: a.color }}>{a.label.slice(0, 2)}</span>
                  <span className="min-w-0">
                    <span className="block font-semibold text-sm group-hover:underline">{a.label}</span>
                    <span className="block text-[11px] text-[var(--color-text-muted)] truncate">{a.blurb}</span>
                  </span>
                </button>
                <div className="grid grid-cols-2 sm:grid-cols-1 gap-0.5">
                  {(open ? items : main).map(pageButton)}
                  {more.length > 0 && (
                    <button type="button" aria-expanded={open} data-testid={`launcher-more-${a.id}`}
                            onClick={() => setMoreOpen((c) => (open ? c.filter((x) => x !== a.id) : [...c, a.id]))}
                            className="px-2 py-2 sm:py-1.5 rounded text-xs text-left text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)]">
                      {open ? "Fewer" : `+ ${more.length} more`}
                    </button>
                  )}
                </div>
              </section>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
