// Birthdays, anniversaries and special dates: when does a yearly date next come round (IST calendar dates).

const parse = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
  return m ? { y: +m[1], m: +m[2], d: +m[3] } : null;
};
const utc = (y, m, d) => Date.UTC(y, m - 1, d);

/** Days from `todayIso` until this yearly date next falls (0 = today); 29 Feb falls on 28 Feb in other years. */
export function daysUntil(iso, todayIso) {
  const p = parse(iso);
  const t = parse(todayIso);
  if (!p || !t) return null;
  const leap = (y) => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;
  const on = (y) => (p.m === 2 && p.d === 29 && !leap(y) ? utc(y, 2, 28) : utc(y, p.m, p.d));
  const now = utc(t.y, t.m, t.d);
  let when = on(t.y);
  if (when < now) when = on(t.y + 1);
  return Math.round((when - now) / 86400000);
}

/** The month grid for a calendar: weeks (Monday first) of ISO dates, "" for days outside the month. */
export function monthGrid(year, month) {
  const first = new Date(Date.UTC(year, month - 1, 1));
  const days = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const lead = (first.getUTCDay() + 6) % 7;
  const cells = Array(lead).fill("");
  for (let d = 1; d <= days; d += 1) cells.push(`${year}-${String(month).padStart(2, "0")}-${String(d).padStart(2, "0")}`);
  while (cells.length % 7) cells.push("");
  const weeks = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

/** A WhatsApp greeting link for a birthday / anniversary / special date. */
export function greetingLink(event, company = "") {
  const phone = String(event?.person?.phone || "").replace(/\D/g, "").slice(-10);
  if (phone.length !== 10) return "";
  const first = String(event.person.name || "").replace(/^(Ar\.|Mr\.|Mrs\.|Ms\.|Dr\.)\s*/i, "").split(" ")[0];
  const from = `from all of us${company ? ` at ${company}` : ""}`;
  const text = event.what === "birthday" ? `Happy birthday, ${first}! Warm wishes ${from}.`
    : event.what === "anniversary" ? `Happy anniversary, ${first}! Warm wishes ${from}.`
      : `Dear ${first}, warm wishes on your ${event.label} ${from}.`;
  return `https://wa.me/91${phone}?text=${encodeURIComponent(text)}`;
}
