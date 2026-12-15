import { NAV } from "@/lib/nav";
import { RIDING_SCREENS } from "@/lib/screens";

// The menu screen a route belongs to, when it rides another module's row (Deals rides Quotations): its own page and
// the pages under it (/product-sets/:id). A Role can hide such a screen (lib/screens.js), so its route and every menu
// link to it (side menu, baseplate header) close too.
const RIDING_ITEMS = NAV.filter((n) => RIDING_SCREENS.includes(n.id) && n.to && n.to !== "/")
  .sort((a, b) => b.to.length - a.to.length);

export const ridingItemFor = (path) => {
  const p = String(path || "");
  return RIDING_ITEMS.find((n) => p === n.to || p.startsWith(`${n.to}/`)) || null;
};
