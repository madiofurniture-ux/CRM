import api from "@/lib/api";

let templatesCache = null;
async function templates() {
  if (!templatesCache) {
    const { data } = await api.get("/notifications/templates");
    templatesCache = data;
  }
  return templatesCache;
}

function render(template, vars) {
  return (template || "").replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m));
}

function toE164(phone) {
  const digits = String(phone || "").replace(/\D/g, "").slice(-10);
  return digits.length === 10 ? `91${digits}` : "";
}

/** Builds a wa.me click-to-chat URL for a context ("quote-shared" |
 * "payment-reminder" | "installation-scheduled" | "follow-up"), using the
 * same message copy as an automated notify() send so the two never drift. */
export async function waLink(phone, context, { customerName = "", ref = "" } = {}) {
  const e164 = toE164(phone);
  if (!e164) return null;
  const tpl = await templates();
  const message = render(tpl[context], { customer_name: customerName, ref });
  return `https://wa.me/${e164}?text=${encodeURIComponent(message)}`;
}

/** Fire-and-forget: logs a click-to-chat button press into notification_logs. */
export function logWhatsAppClick(context, { to, customerName = "", refType = "", refId = "" }) {
  api.post("/notifications/whatsapp-click", {
    context, to, customer_name: customerName, ref_type: refType, ref_id: refId,
  }).catch(() => {});
}

// ── Click-to-chat links any screen can use (the composer, and drafts from the AI follow-ups) ──────────────────
// Free and needs no WhatsApp Business account: the link opens the staff member's own WhatsApp with the text in
// place, and nothing is sent until they press send there. "app" is wa.me (the phone app, or WhatsApp's page that
// offers the desktop app / WhatsApp Web); "web" opens web.whatsapp.com straight away, for staff working on a
// computer with WhatsApp Web signed in.
const MODE_KEY = "madio.whatsapp.mode";

export function isPhoneDevice() {
  if (typeof window === "undefined") return false;
  const coarse = window.matchMedia?.("(pointer: coarse)")?.matches;
  return !!coarse || /Android|iPhone|iPad|iPod/i.test(window.navigator?.userAgent || "");
}

/** "app" or "web": what this person picked last on this device, else the app on a phone and WhatsApp Web on a computer. */
export function preferredWhatsAppMode() {
  try {
    const saved = window.localStorage.getItem(MODE_KEY);
    if (saved === "app" || saved === "web") return saved;
  } catch { /* private mode */ }
  return isPhoneDevice() ? "app" : "web";
}

export function setPreferredWhatsAppMode(mode) {
  try { window.localStorage.setItem(MODE_KEY, mode === "web" ? "web" : "app"); } catch { /* private mode */ }
}

/** The link that opens a chat with `number` (wa.me digits, country code first: 919876543210) and `text` typed in.
 * "" with no number. */
export function whatsappHref(number, text = "", mode = preferredWhatsAppMode()) {
  const n = String(number || "").replace(/\D/g, "");
  if (!n) return "";
  const t = encodeURIComponent(text || "");
  return mode === "web"
    ? `https://web.whatsapp.com/send?phone=${n}${t ? `&text=${t}` : ""}`
    : `https://wa.me/${n}${t ? `?text=${t}` : ""}`;
}
