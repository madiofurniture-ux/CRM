import { googleCalendarUrl, meetTimeProblem } from "./calendar";

test("builds a Google Calendar template link in IST", () => {
  const url = new URL(googleCalendarUrl({ title: "Site visit", date: "2026-10-19", start_time: "10:30", end_time: "11:15",
    location: "Kondapur", agenda: "Measure", with_person: "Ravi" }));
  expect(url.origin + url.pathname).toBe("https://calendar.google.com/calendar/render");
  expect(url.searchParams.get("action")).toBe("TEMPLATE");
  expect(url.searchParams.get("dates")).toBe("20261019T103000/20261019T111500");
  expect(url.searchParams.get("ctz")).toBe("Asia/Kolkata");
  expect(url.searchParams.get("details")).toBe("With: Ravi\nMeasure");
  expect(url.searchParams.get("location")).toBe("Kondapur");
});

test("no link without a date and start time", () => {
  expect(googleCalendarUrl({ title: "x", date: "", start_time: "10:00" })).toBe("");
});

test("end must be after start", () => {
  expect(meetTimeProblem("11:00", "10:00")).toMatch(/end after/);
  expect(meetTimeProblem("10:00", "10:00")).toMatch(/end after/);
  expect(meetTimeProblem("10:00", "10:30")).toBe("");
});
