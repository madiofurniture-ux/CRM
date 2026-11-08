import { useMemo, useRef, useState } from "react";
import { toPng } from "html-to-image";
import Topbar from "@/components/Topbar";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { companyLogo, divisionLogo } from "@/lib/brand";
import { toast } from "sonner";
import { Download } from "lucide-react";

// Common occasions this business wishes customers/architects for. "Custom" leaves heading and
// message blank for anything not listed (a launch, a milestone, a regional festival).
const OCCASIONS = [
  { id: "diwali", label: "Diwali", heading: "Happy Diwali!",
    message: "Wishing you and your family a Diwali filled with light, warmth and happiness." },
  { id: "new-year", label: "New Year", heading: "Happy New Year!",
    message: "Wishing you a joyous, prosperous and beautifully designed year ahead." },
  { id: "dussehra", label: "Dussehra", heading: "Happy Dussehra!",
    message: "Wishing you victory over every challenge, this Dussehra and always." },
  { id: "ugadi", label: "Ugadi / Gudi Padwa", heading: "Happy Ugadi!",
    message: "Wishing you a bright, fresh start to the new year." },
  { id: "sankranti", label: "Sankranti / Pongal", heading: "Happy Sankranti!",
    message: "Wishing you a harvest of happiness and prosperity." },
  { id: "holi", label: "Holi", heading: "Happy Holi!",
    message: "Wishing you a Holi as colourful and joyful as your dreams." },
  { id: "ganesh-chaturthi", label: "Ganesh Chaturthi", heading: "Happy Ganesh Chaturthi!",
    message: "May Lord Ganesha bring happiness, prosperity and new beginnings to your home." },
  { id: "onam", label: "Onam", heading: "Happy Onam!",
    message: "Wishing you a prosperous Onam, filled with joy and togetherness." },
  { id: "christmas", label: "Christmas", heading: "Merry Christmas!",
    message: "Wishing you a Christmas filled with warmth, joy and togetherness." },
  { id: "independence-day", label: "Independence Day", heading: "Happy Independence Day!",
    message: "Wishing you a proud and joyful Independence Day." },
  { id: "republic-day", label: "Republic Day", heading: "Happy Republic Day!",
    message: "Wishing you a proud Republic Day." },
  { id: "eid", label: "Eid", heading: "Eid Mubarak!",
    message: "Wishing you and your family peace, happiness and togetherness." },
  { id: "custom", label: "Custom / Other", heading: "", message: "" },
];

const CARD_PX = 380;          // on-screen editing size
const EXPORT_SCALE = 1080 / CARD_PX;   // exported PNG lands at 1080×1080

function hexToRgb(hex) {
  const h = (hex || "#0062D2").replace("#", "");
  const n = h.length === 3 ? h.split("").map((c) => c + c).join("") : h.padEnd(6, "0").slice(0, 6);
  return [parseInt(n.slice(0, 2), 16), parseInt(n.slice(2, 4), 16), parseInt(n.slice(4, 6), 16)];
}
/** A deep, readable-on-cream shade of a (possibly pale) brand color. */
function deepen(hex) {
  const [r, g, b] = hexToRgb(hex);
  const f = 0.55; // how far toward black
  return `rgb(${Math.round(r * (1 - f))}, ${Math.round(g * (1 - f))}, ${Math.round(b * (1 - f))})`;
}
/** The same color, almost white — a soft corner wash so the card still reads as "this division". */
function wash(hex) {
  const [r, g, b] = hexToRgb(hex);
  const f = 0.93; // how far toward white
  return `rgb(${Math.round(r + (255 - r) * f)}, ${Math.round(g + (255 - g) * f)}, ${Math.round(b + (255 - b) * f)})`;
}

const GOLD = "#B8903F";

export default function Greetings() {
  const { user, tenant } = useAuth();
  const { divisions } = useTenantConfig();
  const isAdmin = user?.role === "admin";
  const [divisionSlug, setDivisionSlug] = useState("");     // "" = MADIO Group / company-wide
  const [occasionId, setOccasionId] = useState(OCCASIONS[0].id);
  const [heading, setHeading] = useState(OCCASIONS[0].heading);
  const [message, setMessage] = useState(OCCASIONS[0].message);
  const [downloading, setDownloading] = useState(false);
  const cardRef = useRef(null);

  const division = divisions.find((d) => d.slug === divisionSlug) || null;
  const groupName = tenant?.display_name && tenant.display_name !== "MADIO CRM" ? tenant.display_name : "MADIO Group";
  const fromName = division ? `Team ${division.name}` : `Team ${groupName}`;
  const brand = division?.brand_color || "#0062D2";
  const logoSrc = division ? divisionLogo(tenant, division, divisions) : companyLogo(tenant);

  const pickOccasion = (id) => {
    setOccasionId(id);
    const o = OCCASIONS.find((x) => x.id === id);
    setHeading(o?.heading || "");
    setMessage(o?.message || "");
  };

  const cardStyle = useMemo(() => ({
    width: CARD_PX, height: CARD_PX, background:
      `radial-gradient(circle at 85% 12%, ${wash(brand)} 0%, #FBF6EC 55%)`,
  }), [brand]);

  const download = async () => {
    if (!cardRef.current || downloading) return;
    setDownloading(true);
    try {
      // skipFonts: the Google Fonts stylesheet has no CORS header, so html-to-image can't read its
      // rules to re-embed them (a harmless but noisy SecurityError) — unneeded anyway, since the
      // fonts are already loaded on the live page and the browser rasterizes with them regardless.
      const dataUrl = await toPng(cardRef.current, { pixelRatio: EXPORT_SCALE, cacheBust: true, skipFonts: true });
      const a = document.createElement("a");
      const who = (division?.slug || "madio").toLowerCase().replace(/[^a-z0-9]+/g, "-");
      a.href = dataUrl;
      a.download = `${who}-${occasionId}-wishes.png`;
      a.click();
    } catch {
      toast.error("Couldn't generate the image — try again");
    } finally {
      setDownloading(false);
    }
  };

  if (!isAdmin) {
    return (
      <>
        <Topbar title="Greetings" />
        <div className="p-10 text-center text-[var(--ink-3)]">Admin access required.</div>
      </>
    );
  }

  return (
    <>
      <Topbar title="Greetings" subtitle="Festive wishes for architects and customers, branded per division" />
      <div className="p-4 md:p-6 grid grid-cols-1 lg:grid-cols-[360px_1fr] gap-6" data-testid="greetings-page">
        <div className="space-y-4">
          <Field label="Division">
            <select value={divisionSlug} onChange={(e) => setDivisionSlug(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="greet-division">
              <option value="">{groupName} (all divisions)</option>
              {divisions.map((d) => <option key={d.slug} value={d.slug}>{d.name}</option>)}
            </select>
          </Field>

          <Field label="Occasion">
            <select value={occasionId} onChange={(e) => pickOccasion(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="greet-occasion">
              {OCCASIONS.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
            </select>
          </Field>

          <Field label="Heading">
            <input value={heading} onChange={(e) => setHeading(e.target.value)} placeholder="Happy Diwali!"
              className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="greet-heading" />
          </Field>

          <Field label="Message">
            <textarea value={message} onChange={(e) => setMessage(e.target.value)} rows={4}
              className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm resize-none" data-testid="greet-message" />
          </Field>

          <Field label="Signed">
            <input value={fromName} onChange={() => {}} disabled
              className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] text-sm text-[var(--ink-2)]" />
          </Field>

          <button onClick={download} disabled={downloading} className="btn-primary w-full disabled:opacity-60" data-testid="greet-download">
            <Download size={14} /> {downloading ? "Generating…" : "Download image"}
          </button>
          <p className="text-xs text-[var(--ink-3)]">
            Downloads as a 1080×1080 image — ready to send on WhatsApp or email to architects and customers.
          </p>
        </div>

        <div className="flex items-start justify-center bg-[var(--surface-2)] rounded-2xl p-8">
          <div ref={cardRef} style={cardStyle} className="relative shadow-xl" data-testid="greet-card">
            <div className="absolute inset-[14px] border border-[rgba(184,144,63,0.55)]" />
            <div className="absolute top-[6px] left-[6px] w-[22px] h-[22px] border-t-2 border-l-2" style={{ borderColor: GOLD }} />
            <div className="absolute top-[6px] right-[6px] w-[22px] h-[22px] border-t-2 border-r-2" style={{ borderColor: GOLD }} />
            <div className="absolute bottom-[6px] left-[6px] w-[22px] h-[22px] border-b-2 border-l-2" style={{ borderColor: GOLD }} />
            <div className="absolute bottom-[6px] right-[6px] w-[22px] h-[22px] border-b-2 border-r-2" style={{ borderColor: GOLD }} />

            <div className="relative h-full flex flex-col items-center justify-between text-center px-8 py-10">
              {logoSrc ? (
                <img src={logoSrc} alt="" className="h-9 max-w-[180px] object-contain" crossOrigin="anonymous" />
              ) : (
                <div className="font-heading font-bold text-sm tracking-wide" style={{ color: deepen(brand) }}>
                  {division ? division.name : groupName}
                </div>
              )}

              <div>
                <div className="font-display italic font-bold text-[30px] leading-tight" style={{ color: deepen(brand) }}>
                  {heading || "Warm Wishes"}
                </div>
                <div className="flex items-center justify-center gap-2 my-4">
                  <span className="w-10 h-px" style={{ background: GOLD }} />
                  <span className="w-1.5 h-1.5 rotate-45" style={{ background: GOLD }} />
                  <span className="w-10 h-px" style={{ background: GOLD }} />
                </div>
                <div className="font-display italic text-[14px] leading-relaxed text-[#5A5248] px-2">
                  {message}
                </div>
              </div>

              <div>
                <div className="text-[9px] tracking-[0.2em] uppercase text-[#8A8275]">With warm wishes</div>
                <div className="font-heading font-bold text-[13px] mt-1" style={{ color: deepen(brand) }}>{fromName}</div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

function Field({ label, children }) {
  return (
    <div>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{label}</label>
      {children}
    </div>
  );
}
