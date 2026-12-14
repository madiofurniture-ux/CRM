import { dueLabel, notContacted, responseState } from "./leadResponse";

const now = new Date("2026-12-15T06:00:00Z");        // 11:30 am in India
const due = (mins) => new Date(now.getTime() + mins * 60000).toISOString();

test("states follow the response time", () => {
  expect(responseState({ response_due_at: due(90) }, now)).toBe("waiting");
  expect(responseState({ response_due_at: due(20) }, now)).toBe("due_soon");
  expect(responseState({ response_due_at: due(-1) }, now)).toBe("overdue");
  expect(responseState({ response_due_at: due(-1), first_contacted_at: due(-5) }, now)).toBe("contacted");
  expect(responseState({}, now)).toBe("");
  expect(responseState({ response_due_at: "junk" }, now)).toBe("");
});

test("not contacted leaves out closed and contacted leads", () => {
  expect(notContacted({ response_due_at: due(10) }, now)).toBe(true);
  expect(notContacted({ response_due_at: due(10) }, now, () => true)).toBe(false);
  expect(notContacted({ response_due_at: due(10), first_contacted_at: due(-1) }, now)).toBe(false);
  expect(notContacted({ stage: "New" }, now)).toBe(false);
});

test("due label is India time, with the date when not today", () => {
  expect(dueLabel("2026-12-15T07:30:00Z", now)).toBe("1:00 pm");
  expect(dueLabel("2026-12-16T06:00:00Z", now)).toBe("16 Dec, 11:30 am");
  expect(dueLabel("", now)).toBe("");
});
