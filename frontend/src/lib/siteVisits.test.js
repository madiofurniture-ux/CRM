import { byDay, typeLabel, visitTime } from "./siteVisits";

test("visits group by day in time order", () => {
  const rows = [{ id: "b", scheduled_at: "2026-12-16T09:00" }, { id: "a", scheduled_at: "2026-12-15T14:00" },
    { id: "c", scheduled_at: "2026-12-15T09:30" }];
  expect(byDay(rows).map(([d, vs]) => [d, vs.map((v) => v.id)])).toEqual([["2026-12-15", ["c", "a"]], ["2026-12-16", ["b"]]]);
  expect(visitTime(rows[0])).toBe("09:00");
  expect(typeLabel("application")).toMatch(/Madio Architectural Plasters/);
  expect(typeLabel("other")).toBe("other");
});
