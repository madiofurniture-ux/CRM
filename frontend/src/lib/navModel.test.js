import { NAV } from "@/lib/nav";
import { SECTIONS, buildSections, makeVisible, sectionLabel, sectionOf } from "@/lib/navModel";

const all = () => true;
const ids = (sections) => sections.flatMap((s) => s.items.map((i) => i.id));

test("every page in nav.js is in exactly one sidebar section, so none can go missing", () => {
  const shown = ids(buildSections(all));
  expect(shown.sort()).toEqual(NAV.map((n) => n.id).sort());
  expect(new Set(shown).size).toBe(shown.length);
});

test("the sections come in the designed order, and the section lists only name real pages", () => {
  expect(SECTIONS.map((s) => s.label)).toEqual(["Home", "Sales", "Catalogue", "Customers", "Delivery", "Stock", "Finance", "Insights", "People", "Setup"]);
  const known = new Set(NAV.map((n) => n.id));
  SECTIONS.forEach((s) => s.ids.forEach((id) => expect(known.has(id)).toBe(true)));
  expect(sectionOf(NAV.find((n) => n.id === "architect-studio"))).toBe("catalogue");
  expect(sectionLabel("finance")).toBe("Finance");
});

test("a page nobody listed still appears, in its app group's section", () => {
  const extra = { id: "brand-new", app: "deliver", to: "/new", label: "New page" };
  const sections = buildSections(all, [...NAV, extra]);
  expect(sections.find((s) => s.id === "delivery").items.map((i) => i.id)).toContain("brand-new");
  expect(sectionOf({ id: "zzz", app: "nonsense" })).toBe("setup");
});

test("empty sections are left out and only visible pages are listed", () => {
  const onlyLeads = buildSections((i) => i.id === "leads");
  expect(onlyLeads.map((s) => s.id)).toEqual(["sales"]);
  expect(ids(onlyLeads)).toEqual(["leads"]);
});

describe("makeVisible: the same rule the other shells use (the server checks again on every call)", () => {
  const item = (over) => ({ id: "x", ...over });
  const rule = (o) => makeVisible({ user: { role: "user" }, canAccess: () => true, canSeeCost: false, ...o });
  test("a grant is required, using perm when the page rides another grant", () => {
    const seen = [];
    const v = makeVisible({ user: { role: "user" }, canAccess: (p) => { seen.push(p); return p === "quotes"; }, canSeeCost: false });
    expect(v(item({ id: "catalogues", perm: "quotes" }))).toBe(true);
    expect(v(item({ id: "leads" }))).toBe(false);
    expect(seen).toEqual(["quotes", "leads"]);
  });
  test("admin-only pages need an administrator; landing-price pages need cost access", () => {
    expect(rule({})(item({ adminOnly: true }))).toBe(false);
    expect(rule({ user: { role: "admin" } })(item({ adminOnly: true }))).toBe(true);
    expect(rule({})(item({ costOnly: true }))).toBe(false);
    expect(rule({ canSeeCost: true })(item({ costOnly: true }))).toBe(true);
  });
  test("switched-off modules stay hidden whatever the grant (reports are off by default)", () => {
    expect(rule({ user: { role: "admin" } })(item({ id: "reports" }))).toBe(false);
    expect(rule({ user: { role: "admin" } })(item({ id: "leads" }))).toBe(true);
  });
  test("a missing canAccess answer is a no", () => {
    expect(rule({ canAccess: () => undefined })(item({}))).toBe(false);
  });
});
