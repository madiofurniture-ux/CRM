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

test("an older lead with only a name opens split, and saving it never asks for fields nobody touched", () => {
  const fields = [
    { key: "name", label: "Name", required: true, editable: true, auto: true, default: "@compose:first_name+surname" },
    { key: "first_name", label: "First name", required: true, editable: true },
    { key: "surname", label: "Surname", editable: true },
    { key: "location", label: "Location", required: true, editable: true },
    { key: "phone", label: "Phone", editable: true },
  ];
  const record = { id: "l1", name: "Kiran Kumar Rao", first_name: "", surname: "", location: "", phone: "7093900628" };
  const v = initialValues(fields, record);
  expect([v.first_name, v.surname]).toEqual(["Kiran", "Kumar Rao"]);
  // only the phone changed: Location was blank before and still is, so it isn't demanded (the server does the same)
  expect(problems(fields, { ...v, phone: "7093900629" }, record)).toEqual({});
  // clearing a required field that had a value is still refused
  expect(problems(fields, { ...v, first_name: "" }, record)).toEqual({ first_name: "First name is required." });
  // a new record is checked in full, as before
  expect(problems(fields, { name: "", first_name: "", location: "" })).toMatchObject({ first_name: "First name is required.", location: "Location is required." });
  expect(buildPayload(fields, { ...v, phone: "7093900629" }, record)).toMatchObject({ first_name: "Kiran", surname: "Kumar Rao", phone: "7093900629" });
});

describe("the phone's country code", () => {
  const { initialValues, buildPayload, problems } = require("./forms");
  const fields = [{ key: "name", type: "text", editable: true }, { key: "phone", type: "phone", label: "Phone", editable: true }];
  test("starts at +91, travels with a new number, and a foreign number is checked against its code", () => {
    const v = initialValues(fields);
    expect(v.phone_country_code).toBe("+91");
    expect(buildPayload(fields, { ...v, name: "ZZ", phone: "501234567", phone_country_code: "+971" }))
      .toEqual({ name: "ZZ", phone: "501234567", phone_country_code: "+971" });
    expect(problems(fields, { ...v, phone: "501234567" }).phone).toMatch(/Indian mobile/);
    expect(problems(fields, { ...v, phone: "501234567", phone_country_code: "+971" }).phone).toBeUndefined();
  });
  test("editing: changing only the code sends the number with it; an untouched record sends neither", () => {
    const rec = { id: "c1", name: "ZZ", phone: "501234567", phone_country_code: "+971" };
    const v = initialValues(fields, rec);
    expect(v.phone_country_code).toBe("+971");
    expect(buildPayload(fields, v, rec)).toEqual({});
    expect(buildPayload(fields, { ...v, phone_country_code: "+974" }, rec)).toEqual({ phone: "501234567", phone_country_code: "+974" });
    const old = { id: "c2", name: "ZZ", phone: "9876543210" };           // saved before codes existed
    expect(initialValues(fields, old).phone_country_code).toBe("+91");
    expect(buildPayload(fields, initialValues(fields, old), old)).toEqual({});
  });
});

describe("WhatsApp numbers", () => {
  const { waNumber } = require("@/components/products/productText");
  test("an Indian number gets 91; another country's gets its own code once", () => {
    expect(waNumber("9876543210")).toBe("919876543210");
    expect(waNumber("501234567", "+971")).toBe("971501234567");
    expect(waNumber("971501234567", "+971")).toBe("971501234567");
    expect(waNumber("")).toBe("");
  });
});

describe("a lead's Reference link", () => {
  const { initialValues, buildPayload } = require("./forms");
  const fields = [{ key: "reference", type: "text", picker: "reference", editable: true }, { key: "location", type: "text", editable: true }];
  it("starts from the record's link and sends nothing when unchanged", () => {
    const rec = { reference: "Navaki", reference_type: "partner", reference_id: "", location: "Kondapur" };
    const v = initialValues(fields, rec);
    expect(v.reference_type).toBe("partner");
    expect(buildPayload(fields, v, rec)).toEqual({});
  });
  it("sends text and link together when a record is picked", () => {
    const rec = { reference: "", location: "" };
    const v = { ...initialValues(fields, rec), reference: "Ar. Kiran", reference_type: "architect", reference_id: "ar1" };
    expect(buildPayload(fields, v, rec)).toEqual({ reference: "Ar. Kiran", reference_type: "architect", reference_id: "ar1" });
  });
  it("typing over a linked reference clears the link", () => {
    const rec = { reference: "Ar. Kiran", reference_type: "architect", reference_id: "ar1" };
    const v = { ...initialValues(fields, rec), reference: "Instagram", reference_type: "", reference_id: "" };
    expect(buildPayload(fields, v, rec)).toEqual({ reference: "Instagram", reference_type: "", reference_id: "" });
  });
});
