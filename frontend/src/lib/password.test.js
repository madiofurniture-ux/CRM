import { PASSWORD_RULES, passwordProblem } from "@/lib/password";

test("the rule matches the server's: 10+ characters with letters and numbers", () => {
  expect(passwordProblem("Short1")).toMatch(/10/);
  expect(passwordProblem("abcdefghijk")).toMatch(/letters and numbers/);
  expect(passwordProblem("12345678901")).toMatch(/letters and numbers/);
  expect(passwordProblem("Sofa2026Blue")).toBe("");
});

test("the checklist ticks each part as it is met", () => {
  const met = (p) => PASSWORD_RULES.filter((r) => r.test(p)).map((r) => r.id);
  expect(met("")).toEqual([]);
  expect(met("abc")).toEqual(["letter"]);
  expect(met("abcdefghij1")).toEqual(["length", "letter", "number"]);
});
