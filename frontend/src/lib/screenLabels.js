// Labels for the screen ticks (components/ScreenTicks.jsx and the "Who can open this" list).
import { NAV } from "@/lib/nav";
import { MODULE_LABELS } from "@/lib/access";
import { PAGE_MODULES } from "@/lib/pageAccess";
import { TICKABLE_SCREENS, isRiding } from "@/lib/screens";

export const MENU_LABELS = {
  overview: "Overview", sell: "Sell", deliver: "Deliver", stock: "Stock", money: "Money", relations: "Relations",
  command: "Command",
};

const navById = Object.fromEntries(NAV.map((n) => [n.id, n]));
const nameOf = (id) => MODULE_LABELS[id] || navById[id]?.label || id;
const joinOr = (xs) => (xs.length <= 1 ? xs.join("") : `${xs.slice(0, -1).join(", ")} or ${xs[xs.length - 1]}`);

/** What else a screen needs, in words: the row (or rows) on the Role that hold its data. */
export function screenNeeds(id) {
  const item = navById[id];
  if (!item) return "";
  if (isRiding(id)) return `Needs View on ${joinOr([].concat(item.perm).map(nameOf))}`;
  const mods = PAGE_MODULES[id];
  return mods ? `Needs View on ${joinOr([].concat(mods).map(nameOf))}` : "";
}

/** The tickable screens by menu, in menu order. */
export function screenGroups() {
  const groups = [];
  for (const item of NAV) {
    if (!TICKABLE_SCREENS.includes(item.id)) continue;
    let g = groups.find((x) => x.app === item.app);
    if (!g) { g = { app: item.app, label: MENU_LABELS[item.app] || item.app, items: [] }; groups.push(g); }
    g.items.push(item);
  }
  return groups;
}
