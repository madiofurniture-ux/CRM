import { countOpen, flagsFor } from "@/lib/billMatching";

const FLAGS = [
  { key: "a", side: "vendor", check: "received_no_bill", ref: "PO-002", party_name: "VEN-001", title: "PO-002: no bill",
    records: [{ label: "PO-002" }], review: null },
  { key: "b", side: "vendor", check: "paid_over_po", ref: "PO-003", party_name: "Glassworks", title: "PO-003: paid more",
    records: [], review: { status: "ok" } },
  { key: "c", side: "customer", check: "receipt_no_order", ref: "RC-2", party_name: "Anil", title: "Receipt RC-2",
    records: [{ label: "₹20,000 by UPI" }], review: null },
];

test("open flags only by default, reviewed ones on request", () => {
  expect(flagsFor(FLAGS).map((f) => f.key)).toEqual(["a", "c"]);
  expect(flagsFor(FLAGS, { showReviewed: true }).map((f) => f.key)).toEqual(["a", "b", "c"]);
  expect(countOpen(FLAGS)).toBe(2);
});

test("side, check and search narrow the list", () => {
  expect(flagsFor(FLAGS, { side: "customer" }).map((f) => f.key)).toEqual(["c"]);
  expect(flagsFor(FLAGS, { check: "received_no_bill" }).map((f) => f.key)).toEqual(["a"]);
  expect(flagsFor(FLAGS, { q: "upi" }).map((f) => f.key)).toEqual(["c"]);
  expect(flagsFor(FLAGS, { q: "glass", showReviewed: true }).map((f) => f.key)).toEqual(["b"]);
  expect(flagsFor(undefined)).toEqual([]);
});
