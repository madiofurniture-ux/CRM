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
  expect(SECTIONS.map((s) => s.label)).toEqual(["Dashboard", "Lead Management", "Customers", "Sales Opportunities", "Quotations", "Architect Studio & Catalogue", "Projects & Orders",
    "After-Sales Service", "Stock & Procurement", "Finance", "Insights & Reports", "People & Administration", "Setup"]);
  const known = new Set(NAV.map((n) => n.id));
  SECTIONS.forEach((s) => s.ids.forEach((id) => expect(known.has(id)).toBe(true)));
  expect(sectionOf(NAV.find((n) => n.id === "architect-studio"))).toBe("catalogue");
  expect(sectionLabel("finance")).toBe("Finance");
});

test("a page nobody listed still appears, in its app group's section", () => {
  const extra = { id: "brand-new", app: "deliver", to: "/new", label: "New page" };
  const sections = buildSections(all, [...NAV, extra]);
  expect(sections.find((s) => s.id === "projects").items.map((i) => i.id)).toContain("brand-new");
  expect(sectionOf({ id: "zzz", app: "nonsense" })).toBe("setup");
});

test("empty sections are left out and only visible pages are listed", () => {
  const onlyLeads = buildSections((i) => i.id === "leads");
  expect(onlyLeads.map((s) => s.id)).toEqual(["leads"]);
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

describe("the sidebar follows the sales journey", () => {
  const order = () => buildSections(all).flatMap((s) => s.items.map((i) => i.id));
  const at = (id) => order().indexOf(id);
  test("lead -> follow-up -> customer -> opportunity -> quotation -> project -> service come in that order", () => {
    const journey = ["leads", "followups", "customers", "pipeline", "quotes", "projects", "service"];
    journey.reduce((prev, id) => { expect(at(id)).toBeGreaterThan(prev); return at(id); }, -1);
  });
  test("daily sales work is nearer the top than administration", () => {
    ["leads", "quotes", "projects"].forEach((id) => {
      ["roles", "forms", "data-centre", "go-live", "audit-trail"].forEach((admin) => expect(at(id)).toBeLessThan(at(admin)));
    });
    expect(buildSections(all).slice(-2).map((s) => s.id)).toEqual(["people", "setup"]);
  });
  test("purchase orders have one primary place (Stock & Procurement), manufacturer orders another (Projects & Orders)", () => {
    const where = (id) => buildSections(all).find((s) => s.items.some((i) => i.id === id)).id;
    expect(where("purchase-orders")).toBe("stock");
    expect(where("manufacturer-orders")).toBe("projects");
  });
  test("a sales user with only sales grants sees no stock, finance, insight or setup headings", () => {
    const sales = new Set(["dashboard", "leads", "customers", "quotes", "projects"]);
    const sections = buildSections((i) => [].concat(i.perm || i.id).some((p) => sales.has(p)) && !i.adminOnly);
    expect(sections.map((s) => s.id)).toEqual(["dashboard", "leads", "customers", "quotations", "catalogue", "projects", "aftersales"]);
  });
});
