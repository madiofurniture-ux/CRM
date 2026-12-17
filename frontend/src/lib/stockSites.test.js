import { bySite, qtyAt, siteSplitLabel, mainSite } from "@/lib/stockSites";

const SITES = [{ id: "k", name: "Kondapur", default: true }, { id: "b", name: "Bollaram" }];

test("the main site holds what the other sites and the road don't", () => {
  const item = { qty: 10, site_stock: [{ site_id: "b", qty: 4 }], in_transit: 1 };
  expect(bySite(item, SITES)).toEqual([
    { site_id: "k", name: "Kondapur", qty: 5, main: true },
    { site_id: "b", name: "Bollaram", qty: 4, main: false },
  ]);
  expect(qtyAt(item, SITES, "k")).toBe(5);
  expect(qtyAt(item, SITES, "b")).toBe(4);
  expect(qtyAt(item, SITES, "All")).toBe(10);
  expect(siteSplitLabel(item, SITES)).toBe("Kondapur 5 · Bollaram 4 · 1 on the way");
});

test("no sites saved, bad numbers and an unknown site", () => {
  expect(mainSite([])).toBe(null);
  expect(bySite({ qty: 3 }, [])).toEqual([]);
  expect(qtyAt({ qty: "x" }, SITES, "k")).toBe(0);
  expect(qtyAt({ qty: 2 }, SITES, "zz")).toBe(0);
  expect(siteSplitLabel({ qty: 0 }, SITES)).toBe("");
});
