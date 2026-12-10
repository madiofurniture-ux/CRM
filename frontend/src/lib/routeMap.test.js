import fs from "fs";
import path from "path";
import { NAV } from "@/lib/nav";
import { navItemForPath } from "@/lib/apps";
import { HIDDEN_FROM_SIDEBAR, buildSections } from "@/lib/navModel";

// Every route App.js serves behind a sign-in must belong to a menu entry (its own, or its parent's), so the sidebar can
// highlight it and no page is orphaned. Reading App.js keeps this honest as routes are added.
const routes = () => {
  const src = fs.readFileSync(path.join(__dirname, "..", "App.js"), "utf8");
  // A page list may be a named constant (`const SELLING = ["leads", ...]; ... page={SELLING}`): resolve it here.
  const consts = Object.fromEntries([...src.matchAll(/^const ([A-Z_]+) = (\[[^\]]*\]);/gm)].map((m) => [m[1], m[2]]));
  return [...src.matchAll(/<Route path="([^"]+)" element=\{<ProtectedRoute page=(?:"([^"]+)"|\{(\[[^\]]*\])\}|\{([A-Z_]+)\})/g)]
    .map((m) => ({ path: m[1], page: m[2] ? [m[2]] : JSON.parse(m[3] || consts[m[4]]) }));
};
const concrete = (p) => p.replace(/:[A-Za-z]+/g, "abc123");

test("App.js has routes to check", () => { expect(routes().length).toBeGreaterThan(50); });

test("every protected route resolves to a menu entry (never to the Dashboard by default)", () => {
  routes().forEach(({ path: p }) => {
    const item = navItemForPath(concrete(p));
    if (p === "/") expect(item.id).toBe("dashboard");
    else expect({ route: p, item: item.id === "dashboard" ? "FELL BACK TO DASHBOARD" : item.id }).toEqual({ route: p, item: expect.not.stringMatching(/^FELL BACK/) });
  });
});

test("every menu route is served, and no two entries share a route", () => {
  const served = new Set([...routes().map((r) => r.path), "/"]);        // "/" (Dashboard) is declared apart from the others
  NAV.forEach((n) => expect({ id: n.id, served: served.has(n.to) }).toEqual({ id: n.id, served: true }));
  const tos = NAV.map((n) => n.to);
  expect(new Set(tos).size).toBe(tos.length);
  const labels = NAV.map((n) => n.label);
  expect(new Set(labels).size).toBe(labels.length);
});

test("a route's grant is the same one its menu entry uses (a hidden link is never the only gate)", () => {
  routes().forEach(({ path: p, page }) => {
    const entry = NAV.find((n) => n.to === p);
    if (!entry) return;                                   // sub-pages ride their parent's menu entry
    const grant = [].concat(entry.perm || entry.id);
    expect({ route: p, same: [...grant].sort().join() === [...page].sort().join() }).toEqual({ route: p, same: true });
  });
});

test("the whole menu is a partition: every entry in one section, and all routes reachable by a full-access admin", () => {
  const sections = buildSections(() => true);
  const flat = sections.flatMap((s) => s.items.map((i) => i.id));
  // Except pages deliberately folded into another screen (navModel.js HIDDEN_FROM_SIDEBAR) — still routed,
  // just not their own sidebar entry.
  expect(flat.sort()).toEqual(NAV.map((n) => n.id).filter((id) => !HIDDEN_FROM_SIDEBAR.includes(id)).sort());
});
