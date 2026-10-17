// A legacy Lead/Visitor record (or one converted between the two) may only ever have had a single
// `name` field — no first_name/surname split. Best-effort split on the first space so opening one
// for edit doesn't dump everything into "First Name" with Surname blank. Shared by Leads.jsx and
// Visitors.jsx so both forms treat an un-split legacy name the same way.
export const splitLegacyName = (name) => {
  const parts = String(name || "").trim().split(/\s+/);
  if (parts.length < 2) return { first_name: parts[0] || "", surname: "" };
  return { first_name: parts[0], surname: parts.slice(1).join(" ") };
};
