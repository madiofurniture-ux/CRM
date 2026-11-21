import { splitLegacyName } from "@/lib/personName";
// Pure helpers for the configurable forms (backend/forms.py is the authority; these mirror its rules so the screen can guide).
import { todayIST } from "@/lib/format";
import { countryCodeKey, validatePhoneForCountry } from "@/lib/phone";

/** The phone fields that carry a country code beside them: the record's main `phone`. */
export const hasCountryCode = (f) => f.type === "phone" && f.key === "phone";
/** A lead's Reference is picked from the company's records: it carries `reference_type` / `reference_id` beside it. */
export const hasReferenceLink = (f) => f.picker === "reference";
export const REFERENCE_LINK = ["reference_type", "reference_id"];

const NOT_TODAY = new Set(["completion_date"]);
export const isCustom = (key) => String(key).startsWith("custom:");
const customKey = (key) => key.slice(7);
export const blank = (v) => v === null || v === undefined || (typeof v === "string" && !v.trim()) || (Array.isArray(v) && !v.length);
export const norm = (v) => (blank(v) ? "" : String(v).trim());

/** Does a {field, op, value} condition hold for these values? No condition always holds. */
export function holds(cond, values) {
  if (!cond) return true;
  const cur = values[cond.field];
  switch (cond.op) {
    case "blank": return blank(cur);
    case "nonblank": return !blank(cur);
    case "ne": return norm(cur).toLowerCase() !== norm(cond.value).toLowerCase();
    case "in": return (cond.value || []).some((v) => norm(v).toLowerCase() === norm(cur).toLowerCase());
    default: return norm(cur).toLowerCase() === norm(cond.value).toLowerCase();
  }
}

export function resolveDefault(field, values) {
  const d = field.default;
  if (d === "@today") return todayIST();
  if (typeof d === "string" && d.startsWith("@field:")) return values[d.slice(7)] ?? "";
  // "@compose:a+b" joins other fields' current values with a space, skipping blanks (e.g. first_name+surname -> name).
  if (typeof d === "string" && d.startsWith("@compose:")) {
    return d.slice(9).split("+").map((k) => (values[k] ?? "").toString().trim()).filter(Boolean).join(" ");
  }
  return d ?? (field.type === "boolean" ? false : "");
}

const read = (record, key) => (isCustom(key) ? (record?.custom_fields || {})[customKey(key)] : record?.[key]);

/** Starting values: the record's own where it has them, else the form's default. Auto defaults (@today, @field:x) are filled last. */
export function initialValues(fields, record = null) {
  const out = {};
  fields.forEach((f) => {
    const v = read(record, f.key);
    out[f.key] = v !== undefined && v !== null ? v : record ? (f.type === "boolean" ? false : "") : (f.auto ? "" : resolveDefault(f, {}));
  });
  // A record that only ever had one `name` (made from a contact, a conversion, an import or the assistant) opens with it split
  // into First name / Surname, as the full Leads and Visitors forms do, so the person isn't asked to type it again.
  if (record && fields.some((f) => f.key === "first_name") && blank(out.first_name) && !blank(record.name)) {
    const split = splitLegacyName(record.name);
    out.first_name = split.first_name;
    if (fields.some((f) => f.key === "surname") && blank(out.surname)) out.surname = split.surname;
  }
  fields.filter(hasCountryCode).forEach((f) => { out[countryCodeKey(f.key)] = record?.[countryCodeKey(f.key)] || "+91"; });
  if (fields.some(hasReferenceLink)) REFERENCE_LINK.forEach((k) => { out[k] = record?.[k] || ""; });
  if (!record) {
    fields.filter((f) => f.auto).forEach((f) => { out[f.key] = resolveDefault(f, out); });
    // A new record starts with today in every empty date field. (Not a completion date: that would mark new work as finished.)
    fields.filter((f) => f.type === "date" && !NOT_TODAY.has(f.key) && blank(out[f.key])).forEach((f) => { out[f.key] = todayIST(); });
  }
  return out;
}

/** The fields to show right now, hiding those whose show-if fails. */
export const shownFields = (fields, values) => fields.filter((f) => !f.hidden && holds(f.show_if, values));

/** Mirror of the server's required rules, for messages before saving. Editing (`record` given): like the server
 * (forms.enforce), a required field is only asked for when the person changed it, so an older record that never had
 * it (no Location on a lead made before the field was required) can still be saved. */
export function problems(fields, values, record = null) {
  const out = {};
  const before = record ? initialValues(fields, record) : null;
  fields.forEach((f) => {
    if (f.hidden || !holds(f.show_if, values) || !f.editable) return;
    const v = values[f.key];
    const untouched = before && norm(v) === norm(before[f.key]);
    const need = !untouched && (f.required || (f.required_if && holds(f.required_if, values)));
    if (need && blank(v)) out[f.key] = `${f.label} is required.`;
    else if (!blank(v) && f.options?.length && !f.options.map((o) => o.toLowerCase()).includes(String(v).toLowerCase())) out[f.key] = `${f.label} must be one of: ${f.options.join(", ")}.`;
    else if (!blank(v) && f.type === "number" && Number.isNaN(Number(v))) out[f.key] = `${f.label} must be a number.`;
    else if (!blank(v) && f.type === "number" && f.min != null && Number(v) < f.min) out[f.key] = `${f.label} must be at least ${f.min}.`;
    else if (!blank(v) && f.type === "number" && f.max != null && Number(v) > f.max) out[f.key] = `${f.label} must be at most ${f.max}.`;
    else if (!blank(v) && f.max_length && String(v).length > f.max_length) out[f.key] = `${f.label} is longer than ${f.max_length} characters.`;
    else if (!blank(v) && hasCountryCode(f) && (!before || !untouched || values[countryCodeKey(f.key)] !== before[countryCodeKey(f.key)])) {
      const check = validatePhoneForCountry(v, values[countryCodeKey(f.key)]);
      if (!check.valid) out[f.key] = check.message;
    }
  });
  return out;
}

const cast = (f, v) => (f.type === "number" ? (blank(v) ? "" : Number(v)) : typeof v === "string" ? v.trim() : v);

/** The body to send. Creating: every field with a value. Editing: ONLY editable fields the person changed, so omitted fields keep their stored values. */
export function buildPayload(fields, values, record = null) {
  const body = {};
  const custom = {};
  fields.forEach((f) => {
    if (!f.editable && record) return;
    const v = cast(f, values[f.key]);
    if (record) {
      if (norm(v) === norm(read(record, f.key))) return;
    } else if (blank(v) && f.type !== "boolean") return;
    if (isCustom(f.key)) custom[customKey(f.key)] = blank(v) && f.type !== "boolean" ? null : v;
    else body[f.key] = v;
  });
  // A phone's country code goes with it: when either changed (or on a new record with a number), both are sent, so the
  // server checks the number against its code.
  fields.filter(hasCountryCode).forEach((f) => {
    if (!f.editable && record) return;
    const ck = countryCodeKey(f.key);
    const c = values[ck] || "+91";
    const phone = cast(f, values[f.key]);
    if (record) {
      if (c === (record[ck] || "+91") && !(f.key in body)) return;
      body[f.key] = phone;
    } else if (blank(phone)) return;
    body[ck] = c;
  });
  // The Reference link goes with its text: when either changed (or a new record has a link), all three are sent.
  fields.filter(hasReferenceLink).forEach((f) => {
    if (!f.editable && record) return;
    const linkChanged = REFERENCE_LINK.some((k) => norm(values[k]) !== norm(record?.[k]));
    if (!linkChanged && !(f.key in body)) return;
    if (!(f.key in body)) body[f.key] = cast(f, values[f.key]);
    REFERENCE_LINK.forEach((k) => { body[k] = values[k] || ""; });
  });
  if (Object.keys(custom).length) body.custom_fields = custom;
  return body;
}

export function groupBySection(fields, sections) {
  const order = Object.fromEntries((sections || []).map((s, i) => [s.id, i]));
  const label = Object.fromEntries((sections || []).map((s) => [s.id, s.label]));
  const groups = [];
  fields.forEach((f) => {
    let g = groups.find((x) => x.id === f.section);
    if (!g) { g = { id: f.section, label: label[f.section] || "", order: order[f.section] ?? 99, fields: [] }; groups.push(g); }
    g.fields.push(f);
  });
  return groups.sort((a, b) => a.order - b.order);
}

/** Swap an item with its neighbour (`dir` -1 up, +1 down); returns a new array. */
export function moveItem(list, index, dir) {
  const to = index + dir;
  if (to < 0 || to >= list.length) return list;
  const next = list.slice();
  [next[index], next[to]] = [next[to], next[index]];
  return next;
}
