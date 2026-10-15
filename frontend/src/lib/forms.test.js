import { buildPayload, groupBySection, holds, initialValues, moveItem, problems, resolveDefault } from "./forms";

const F = (key, extra = {}) => ({ key, label: key, type: "text", editable: true, required: false, options: [], ...extra });

test("conditions: eq, ne, in, blank and nonblank", () => {
  expect(holds(null, {})).toBe(true);
  expect(holds({ field: "p", op: "eq", value: "Hot" }, { p: "hot" })).toBe(true);
  expect(holds({ field: "p", op: "ne", value: "Hot" }, { p: "Low" })).toBe(true);
  expect(holds({ field: "p", op: "in", value: ["A", "B"] }, { p: "b" })).toBe(true);
  expect(holds({ field: "p", op: "blank" }, { p: " " })).toBe(true);
  expect(holds({ field: "p", op: "nonblank" }, { p: "x" })).toBe(true);
});

test("auto defaults fill today and copy another field, and a record's own values win", () => {
  expect(resolveDefault(F("d", { default: "@today" }), {})).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  expect(resolveDefault(F("r", { default: "@field:source" }), { source: "Walk-in" })).toBe("Walk-in");
  const fields = [F("name"), F("source"), F("reference", { auto: true, default: "@field:source" }), F("custom:site", { type: "select" })];
  expect(initialValues(fields, { name: "A", source: "Web", custom_fields: { site: "Done" } })).toEqual({ name: "A", source: "Web", reference: "", "custom:site": "Done" });
});

test("problems: required, conditional-required, options, hidden and read-only fields", () => {
  const fields = [F("name", { required: true }), F("next", { required_if: { field: "p", op: "eq", value: "Hot" } }), F("p", { options: ["Low", "Hot"] }),
    F("wa", { show_if: { field: "email", op: "nonblank" }, required: true }), F("locked", { required: true, editable: false })];
  expect(Object.keys(problems(fields, { name: "", p: "Hot", next: "", email: "" }))).toEqual(["name", "next"]);
  expect(problems(fields, { name: "x", p: "Mid" }).p).toMatch(/one of/);
});

test("editing sends only what changed, leaves out read-only fields, and sends custom fields as a partial set", () => {
  const fields = [F("name"), F("email"), F("locked", { editable: false }), F("custom:site", { type: "select" }), F("custom:house")];
  const record = { name: "A", email: "a@x.com", locked: "L", custom_fields: { site: "Done", house: "1" } };
  const values = { name: "A", email: "b@x.com", locked: "changed", "custom:site": "Pending", "custom:house": "1" };
  expect(buildPayload(fields, values, record)).toEqual({ email: "b@x.com", custom_fields: { site: "Pending" } });
  expect(buildPayload(fields, { ...values, email: "a@x.com", "custom:site": "Done" }, record)).toEqual({});
});

test("creating sends every filled field and casts numbers", () => {
  const fields = [F("name"), F("value", { type: "number" }), F("email")];
  expect(buildPayload(fields, { name: " A ", value: "1200", email: "" })).toEqual({ name: "A", value: 1200 });
});

test("sections group in configured order, and reordering swaps neighbours without mutating", () => {
  const g = groupBySection([F("a", { section: "s2" }), F("b", { section: "s1" })], [{ id: "s1", label: "One" }, { id: "s2", label: "Two" }]);
  expect(g.map((x) => x.id)).toEqual(["s1", "s2"]);
  const list = [1, 2, 3];
  expect(moveItem(list, 0, 1)).toEqual([2, 1, 3]);
  expect(moveItem(list, 0, -1)).toBe(list);
  expect(list).toEqual([1, 2, 3]);
});

test("a new record starts with today in every empty date field, but not completion and not when editing", () => {
  const fields = [F("start_date", { type: "date" }), F("target_date", { type: "date", default: "2030-01-01" }), F("completion_date", { type: "date" }), F("name")];
  const fresh = initialValues(fields);
  expect(fresh.start_date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  expect(fresh.target_date).toBe("2030-01-01");
  expect(fresh.completion_date).toBe("");
  const edit = initialValues(fields, { name: "A" });
  expect(edit.start_date).toBe("");
});
