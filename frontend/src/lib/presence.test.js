import { lastSeenText, STATUS, MY_CHOICES } from "./presence";

test("last seen wording", () => {
  const now = Date.parse("2026-10-18T10:00:00Z");
  expect(lastSeenText("2026-10-18T09:55:00Z", now)).toBe("seen 5 min ago");
  expect(lastSeenText("2026-10-18T07:00:00Z", now)).toBe("seen 3 h ago");
  expect(lastSeenText("2026-10-12T07:00:00Z", now)).toBe("seen 12 Oct");
  expect(lastSeenText("", now)).toBe("not seen yet");
});

test("every status a person can pick has a label and a colour", () => {
  MY_CHOICES.filter(([v]) => v).forEach(([v]) => expect(STATUS[v].dot).toMatch(/^bg-/));
  expect(STATUS.offline.label).toBe("Offline");
});
