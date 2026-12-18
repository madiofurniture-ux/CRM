import { useMemo } from "react";
import { Link, useLocation } from "react-router-dom";
import { LayoutDashboard, Menu, Sparkles } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { navItemForPath } from "@/lib/apps";
import { makeVisible, quickItems } from "@/lib/navModel";
import { openAskMadio } from "@/components/AskMadio";

// Full-screen flows that have their own bottom action bar: the tab bar steps aside there.
const OWN_BOTTOM_BAR = ["/quotes/walk", "/quotes/builder", "/virtual-catalogue"];
export const showsTabBar = (pathname) => !OWN_BOTTOM_BAR.some((p) => pathname.startsWith(p));

/** Phones and portrait tablets: four tabs one tap away, and Menu for the rest. The four are the Role's phone tabs when
 * an admin picked them (Roles & Permissions), otherwise the set that fits what the person opens (navModel TAB_SETS):
 * sales get Home, Leads, Store walk, Quotes; accounts Home, Outstanding, Invoices, Payments; stock and delivery their own.
 * Ask MADIO sits in the middle, the way Salesforce mobile keeps Agentforce and Dynamics keeps Copilot one tap away: it
 * opens the same full-screen panel as the sparkle button in the top bar (one panel, one conversation). */
export default function MobileTabBar({ onMenu }) {
  const { pathname } = useLocation();
  const { user, roles, canAccess, canOpen, canSeeCost } = useAuth();
  const roleTabs = (roles || []).find((r) => r.id === user?.role_id)?.mobile_tabs;
  const items = useMemo(() => quickItems(makeVisible({ user, canAccess, canOpen, canSeeCost }), undefined, undefined,
    { roleTabs, isAdmin: user?.role === "admin" }), [user, roleTabs, canAccess, canOpen, canSeeCost]);
  const current = navItemForPath(pathname);
  if (!showsTabBar(pathname)) return null;
  const cell = "touch-target flex-1 min-w-0 flex flex-col items-center justify-center gap-0.5 py-1.5 text-[11px] font-medium rounded-[var(--radius-md)] focus-visible:outline-2 focus-visible:outline-[var(--color-primary)]";
  const middle = Math.ceil(items.length / 2);
  const ask = (
    <button key="ask-madio" type="button" onClick={openAskMadio} data-testid="tab-ask-madio" aria-label="Ask MADIO"
            className={`${cell} text-[var(--color-primary-hover)]`}>
      <span className="grid place-items-center w-11 h-7 rounded-full bg-[var(--color-primary-soft)]"><Sparkles size={19} aria-hidden="true" /></span>
      <span className="truncate max-w-full">Ask</span>
    </button>
  );
  return (
    <nav aria-label="Quick menu" data-testid="mobile-tabbar"
         className="lg:hidden fixed inset-x-0 bottom-0 z-40 bg-[var(--color-surface)] border-t border-[var(--color-border)] shadow-[0_-2px_10px_rgba(0,0,0,0.05)]"
         style={{ paddingBottom: "env(safe-area-inset-bottom, 0px)", paddingLeft: "env(safe-area-inset-left, 0px)", paddingRight: "env(safe-area-inset-right, 0px)" }}>
      <div className="max-w-xl mx-auto flex items-stretch gap-0.5 px-1.5 h-16">
        {items.map((item, i) => {
          const Icon = item.icon || LayoutDashboard;
          const active = current?.id === item.id;
          const tab = (
            <Link key={item.id} to={item.to} aria-current={active ? "page" : undefined} data-testid={`tab-${item.id}`}
                  className={`${cell} ${active ? "text-[var(--color-primary-hover)]" : "text-[var(--color-text-muted)] hover:text-[var(--color-text)]"}`}>
              <span className={`grid place-items-center w-11 h-7 rounded-full ${active ? "bg-[var(--color-primary-soft)]" : ""}`}>
                <Icon size={19} strokeWidth={active ? 2.25 : 1.75} aria-hidden="true" />
              </span>
              <span className="truncate max-w-full">{item.short}</span>
            </Link>
          );
          return i === middle ? [ask, tab] : tab;
        })}
        {middle >= items.length && ask}
        <button type="button" onClick={onMenu} data-testid="tab-menu"
                className={`${cell} text-[var(--color-text-muted)] hover:text-[var(--color-text)]`}>
          <span className="grid place-items-center w-11 h-7"><Menu size={19} aria-hidden="true" /></span>
          <span>Menu</span>
        </button>
      </div>
    </nav>
  );
}
