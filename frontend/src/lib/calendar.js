// "Add to Google Calendar" for a meeting: Google's own event-template link, opened in the person's
// Google account (Gmail / Calendar). Times are IST wall-clock with ctz, so Google never shifts the day.

const stamp = (date, time) => `${String(date || "").replace(/-/g, "")}T${String(time || "00:00").replace(":", "")}00`;

export function googleCalendarUrl({ title, date, start_time, end_time, location, agenda, with_person }) {
  if (!date || !start_time) return "";
  const details = [with_person ? `With: ${with_person}` : "", agenda || ""].filter(Boolean).join("\n");
  const params = new URLSearchParams({
    action: "TEMPLATE",
    text: title || "Meeting",
    dates: `${stamp(date, start_time)}/${stamp(date, end_time || start_time)}`,
    ctz: "Asia/Kolkata",
    ...(details ? { details } : {}),
    ...(location ? { location } : {}),
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

/** "" when the times are fine, else what is wrong (shown before saving; the server checks the same). */
export function meetTimeProblem(start, end) {
  if (start && end && end <= start) return "The meeting must end after it starts";
  return "";
}
