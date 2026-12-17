import { useSyncExternalStore } from "react";
import api from "@/lib/api";
import { IS_LIGHT_THEME } from "@/lib/featureFlags";

/**
 * Looks (docs/THEMES.md): a palette, a font pairing and a corner style, drawn from skins.css and free Google
 * fonts. What a screen shows: the person's own pick (`ui_prefs.skin`), else the company's look (business profile
 * `ui_skin`, set by an admin in Business Settings), else Pebble. A copy is kept in this browser so the page opens
 * in the right look before anything has loaded (public/index.html reads it too). A look never changes what anyone
 * may open. Builds on the older dark-header theme keep their one look.
 */
export const SKINS = [
  { id: "pebble", name: "Pebble", note: "Soft and rounded", fonts: "Nunito", mode: "light",
    swatch: ["#f4f2fb", "#5040c8", "#ffffff"], family: "Nunito:wght@400;500;600;700;800" },
  { id: "pebble-night", name: "Pebble Night", note: "Pebble, dark", fonts: "Nunito", mode: "dark",
    swatch: ["#15131f", "#a99cff", "#1f1c2c"], family: "Nunito:wght@400;500;600;700;800" },
  { id: "classic", name: "Classic", note: "Today's Lightning look", fonts: "Manrope + IBM Plex Sans", mode: "light",
    swatch: ["#f3f3f3", "#0176d3", "#ffffff"], family: null },
  { id: "heritage", name: "Heritage", note: "Warm, with a serif heading", fonts: "Playfair Display + Source Sans 3", mode: "light",
    swatch: ["#f8f4ec", "#7a1f2b", "#fffdf9"], family: "Playfair+Display:wght@600;700&family=Source+Sans+3:wght@400;500;600;700" },
  { id: "midnight", name: "Midnight", note: "Dark with gold", fonts: "Poppins + Inter", mode: "dark",
    swatch: ["#0f0f10", "#d4af37", "#19191b"], family: "Poppins:wght@500;600;700&family=Inter:wght@400;500;600;700" },
  { id: "sage", name: "Sage", note: "Calm green", fonts: "Plus Jakarta Sans + DM Sans", mode: "light",
    swatch: ["#f2f6f4", "#0f7a5c", "#ffffff"], family: "Plus+Jakarta+Sans:wght@600;700;800&family=DM+Sans:wght@400;500;600;700" },
];
export const DEFAULT_SKIN = "pebble";
export const SKINS_ENABLED = IS_LIGHT_THEME;
const KEY = "madio.skin";
const BY_ID = Object.fromEntries(SKINS.map((s) => [s.id, s]));
export const validSkin = (v) => typeof v === "string" && Object.prototype.hasOwnProperty.call(BY_ID, v);
export const skinInfo = (id) => BY_ID[id] || BY_ID[DEFAULT_SKIN];

const readLocal = () => { try { const v = window.localStorage.getItem(KEY); return validSkin(v) ? v : null; } catch { return null; } };
const writeLocal = (v) => { try { window.localStorage.setItem(KEY, v); } catch { /* per-browser copy only */ } };

let state = { personal: null, company: null, shown: readLocal() || DEFAULT_SKIN };
const listeners = new Set();
const emit = () => listeners.forEach((fn) => fn());

function loadFonts(id) {
  const fam = BY_ID[id]?.family;
  if (!fam || typeof document === "undefined") return;
  const elId = `skin-font-${id}`;
  if (document.getElementById(elId)) return;
  const link = document.createElement("link");
  link.id = elId;
  link.rel = "stylesheet";
  link.href = `https://fonts.googleapis.com/css2?family=${fam}&display=swap`;
  document.head.appendChild(link);
}

function paint(id) {
  if (!SKINS_ENABLED || typeof document === "undefined") return;
  const root = document.documentElement;
  root.setAttribute("data-skin", id);
  root.setAttribute("data-skin-mode", skinInfo(id).mode);
  loadFonts(id);
}

function recompute() {
  // Until the company's look has loaded, keep what this browser last showed rather than flash the default.
  const shown = state.personal || state.company || state.shown || DEFAULT_SKIN;
  const changed = shown !== state.shown;
  state = { ...state, shown };
  writeLocal(shown);
  paint(shown);
  if (changed) emit();
}

const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
const shownSnap = () => state.shown;
const personalSnap = () => state.personal;
const companySnap = () => state.company;

/** The look on screen now. */
export function useSkin() { return useSyncExternalStore(subscribe, shownSnap, shownSnap); }
/** The person's own pick (null = following the company's look). */
export function usePersonalSkin() { return useSyncExternalStore(subscribe, personalSnap, personalSnap); }
/** The company's look (null until the business profile has loaded). */
export function useCompanySkin() { return useSyncExternalStore(subscribe, companySnap, companySnap); }

/** Paint the look kept in this browser at start-up (before sign-in, too). */
export function paintSaved() { paint(state.shown); }

/** Take the person's own pick from their profile (on sign-in, or when their profile is read again). */
export function adoptPersonalSkin(personal) {
  const p = validSkin(personal) ? personal : null;
  if (p !== state.personal) { state = { ...state, personal: p }; emit(); }
  recompute();
}

/** Take the company's look from the business profile. */
export function adoptCompanySkin(company) {
  if (!validSkin(company)) return;
  if (company !== state.company) { state = { ...state, company }; emit(); }
  recompute();
}

/** Pick your own look (null = follow the company's) and save it on your account. The screen changes at once. */
export function setPersonalSkin(v) {
  const p = validSkin(v) ? v : null;
  state = { ...state, personal: p };
  emit();
  recompute();
  return Promise.resolve().then(() => api.put("/me/preferences", { skin: p })).catch(() => {});
}

/** Admin: set the company's look. Resolves to true when saved. */
export async function setCompanySkin(v) {
  if (!validSkin(v)) return false;
  await api.put("/settings/ui-skin", { skin: v });
  state = { ...state, company: v };
  emit();
  recompute();
  return true;
}

/** For tests. */
export function _resetSkinsForTests() { state = { personal: null, company: null, shown: DEFAULT_SKIN }; emit(); }
