import { toneOf, dueState } from "./statusColors";

test("stages and statuses read by meaning", () => {
  const cases = {
    New: "new", Draft: "new", Contacted: "working", Qualified: "working", Quoted: "proposal", Sent: "proposal",
    Negotiation: "closing", "In Production": "closing", Dispatched: "moving", "Visit Scheduled": "moving",
    Won: "won", Paid: "won", Delivered: "won", Installed: "won", "Fully Settled": "won",
    Lost: "lost", Cancelled: "lost", Overdue: "lost", Rejected: "lost",
    Unpaid: "proposal", "Partially paid": "proposal", "Partially Settled": "proposal",
    "Not converted": "hold", Dormant: "hold", Sold: "hold", High: "lost", Hot: "lost", Low: "hold",
    "": "neutral", Whatever: "neutral",
  };
  Object.entries(cases).forEach(([v, t]) => expect([v, toneOf(v)]).toEqual([v, t]));
});

test("a workflow's own closed stages win, unknown open stages are being worked", () => {
  expect(toneOf("Booked by architect", { terminal: true, won: true })).toBe("won");
  expect(toneOf("Went elsewhere", { terminal: true, won: false })).toBe("lost");
  expect(toneOf("Site visit pending", { terminal: false })).toBe("proposal");
  expect(toneOf("Shade selection", { terminal: false })).toBe("working");
});

test("due dates", () => {
  expect(dueState("2026-11-20", "2026-11-24")).toBe("overdue");
  expect(dueState("2026-11-24", "2026-11-24")).toBe("today");
  expect(dueState("2026-11-26", "2026-11-24")).toBe("soon");
  expect(dueState("2026-12-24", "2026-11-24")).toBe("later");
  expect(dueState("2026-11-20", "2026-11-24", { closed: true })).toBe("none");
  expect(dueState("", "2026-11-24")).toBe("none");
});
