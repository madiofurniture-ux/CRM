import { useSyncExternalStore } from "react";
import api from "@/lib/api";
import { IS_LIGHT_THEME, UI_SHELL } from "@/lib/featureFlags";

/**
 * Top or left menu, chosen by each person (docs/NAVIGATION.md "Top or left menu").
 *   "top"  = the Lightning shell: the app's tabs along the top (components/lightning/*), the default.
 *   "left" = the modern shell: the grouped left-hand menu (components/modern/*).
 * The choice is kept on the person's account (`ui_prefs.menu_layout`, PUT /me/preferences) so it follows them to
 * every device, with a copy in this browser so the page opens in it straight away. Both menus show the same pages
 * by the same access rules, so switching never changes what anyone may open.
 * Only the light theme's two shells can be switched; a build set to REACT_APP_UI_THEME=baseplate or
 * REACT_APP_UI_SHELL=sidebar keeps its one layout.
 */
export const MENU_SWITCHABLE = IS_LIGHT_THEME && (UI_SHELL === "lightning" || UI_SHELL === "modern");
export const DEFAULT_MENU_LAYOUT = UI_SHELL === "modern" ? "left" : "top";
const KEY = "madio.menuLayout";
const valid = (v) => v === "top" || v === "left";

const readLocal = () => { try { const v = window.localStorage.getItem(KEY); return valid(v) ? v : null; } catch { return null; } };
const writeLocal = (v) => { try { window.localStorage.setItem(KEY, v); } catch { /* per-browser copy only */ } };

let current = readLocal() || DEFAULT_MENU_LAYOUT;
const listeners = new Set();

function apply(v) {
  if (!valid(v) || v === current) return;
  current = v;
  writeLocal(v);
  listeners.forEach((fn) => fn());
}

const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
const snapshot = () => current;

export const getMenuLayout = () => current;

/** The shell this person's pages render in: "lightning", "modern", the build's own sidebar, or "baseplate". */
export function shellFor(layout) {
  if (!IS_LIGHT_THEME) return "baseplate";          // the older dark-header layout, never a light shell
  if (!MENU_SWITCHABLE) return UI_SHELL;
  return layout === "left" ? "modern" : "lightning";
}

export function useMenuLayout() { return useSyncExternalStore(subscribe, snapshot, snapshot); }
export function useShell() { return shellFor(useMenuLayout()); }

/** Take the choice saved on the account once the profile has loaded; an account with none gets the default. */
export function adoptAccountLayout(user) {
  if (!MENU_SWITCHABLE || !user) return;
  const saved = user.ui_prefs?.menu_layout;
  apply(valid(saved) ? saved : DEFAULT_MENU_LAYOUT);
}

/** Switch now and save it on the account. The screen changes at once; a failed save keeps this browser's copy. */
export function setMenuLayout(v) {
  if (!MENU_SWITCHABLE || !valid(v)) return Promise.resolve();
  apply(v);
  return Promise.resolve().then(() => api.put("/me/preferences", { menu_layout: v })).catch(() => {});
}

/** For tests: forget the in-memory choice. */
export function _resetMenuLayoutForTests(v = DEFAULT_MENU_LAYOUT) { current = v; listeners.forEach((fn) => fn()); }
