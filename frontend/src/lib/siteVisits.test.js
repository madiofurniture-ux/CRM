import { byDay, typeLabel, visitTime } from "./siteVisits";

test("visits group by day in time order", () => {
  const rows = [{ id: "b", scheduled_at: "2026-12-16T09:00" }, { id: "a", scheduled_at: "2026-12-15T14:00" },
    { id: "c", scheduled_at: "2026-12-15T09:30" }];
  expect(byDay(rows).map(([d, vs]) => [d, vs.map((v) => v.id)])).toEqual([["2026-12-15", ["c", "a"]], ["2026-12-16", ["b"]]]);
  expect(visitTime(rows[0])).toBe("09:00");
  expect(typeLabel("application")).toMatch(/Madio Architectural Plasters/);
  expect(typeLabel("other")).toBe("other");
});

test("a done visit groups on the day it happened", () => {
  const rows = [{ id: "p", scheduled_at: "2026-12-15T09:00" },
    { id: "d", scheduled_at: "2026-12-16T10:00", status: "Done", visit_day: "2026-12-14" }];
  expect(byDay(rows).map(([d, vs]) => [d, vs.map((v) => v.id)])).toEqual([["2026-12-14", ["d"]], ["2026-12-15", ["p"]]]);
});
