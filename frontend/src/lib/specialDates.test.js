import { daysUntil, monthGrid, greetingLink } from "./specialDates";

test("days until a yearly date comes round", () => {
  expect(daysUntil("1985-10-18", "2026-10-18")).toBe(0);
  expect(daysUntil("1985-10-20", "2026-10-18")).toBe(2);
  expect(daysUntil("1985-10-17", "2026-10-18")).toBe(364);
  expect(daysUntil("2000-02-29", "2027-02-01")).toBe(27);        // 28 Feb in a non-leap year
  expect(daysUntil("", "2026-10-18")).toBeNull();
});

test("month grid starts on Monday and pads the weeks", () => {
  const weeks = monthGrid(2026, 10);                               // 1 Oct 2026 is a Thursday
  expect(weeks[0]).toEqual(["", "", "", "2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04"]);
  expect(weeks.flat().filter(Boolean)).toHaveLength(31);
  expect(weeks.every((w) => w.length === 7)).toBe(true);
});

test("WhatsApp wishes", () => {
  const url = new URL(greetingLink({ what: "birthday", person: { name: "Ar. Meera Rao", phone: "+91 98765 43210" } }, "MADIO"));
  expect(url.pathname).toBe("/919876543210");
  expect(url.searchParams.get("text")).toBe("Happy birthday, Meera! Warm wishes from all of us at MADIO.");
  expect(greetingLink({ what: "special", label: "House warming", person: { name: "Ravi", phone: "123" } })).toBe("");
});
