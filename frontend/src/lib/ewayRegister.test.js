import { inTab, needsAction } from "./ewayRegister";

const gen = (state, extra = {}) => ({ status: "Generated", expiry: { state }, ...extra });

test("needs action: file downloaded but not generated, or a bill expiring or expired on the way", () => {
  expect(needsAction({ status: "JSON Exported" })).toBe(true);
  expect(needsAction(gen("Expiring soon"))).toBe(true);
  expect(needsAction(gen("Expired"))).toBe(true);
  expect(needsAction(gen("Valid"))).toBe(false);
  expect(needsAction(gen("Delivered"))).toBe(false);
  expect(needsAction({ status: "Draft" })).toBe(false);
  expect(needsAction({ status: "Cancelled" })).toBe(false);
});

test("tabs split drafts, bills on the way, generated and cancelled", () => {
  const rows = [{ status: "Draft" }, { status: "JSON Exported" }, gen("Valid"), gen("Delivered"), { status: "Cancelled" }];
  const n = (t) => rows.filter((r) => inTab(r, t)).length;
  expect(n("Drafts")).toBe(2);
  expect(n("On the way")).toBe(1);
  expect(n("Generated")).toBe(2);
  expect(n("Cancelled")).toBe(1);
  expect(n("All")).toBe(5);
  expect(n("Needs action")).toBe(1);
});
