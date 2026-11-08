import { useMemo, useRef, useState } from "react";
import { toPng } from "html-to-image";
import Topbar from "@/components/Topbar";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { companyLogo, divisionLogo } from "@/lib/brand";
import { toast } from "sonner";
import {
  Download, Flame, Sparkles, Snowflake, Flower2, Sun, MoonStar, Flag, Leaf,
  Armchair, PaintRoller, DoorOpen,
} from "lucide-react";

// Common occasions this business wishes customers/architects for. Each carries its own accent
// color and border motif (icon, or Holi's colour-splash) so a card actually looks different per
// festival, not just re-labelled. "Custom" leaves everything blank for anything not listed.
const OCCASIONS = [
  { id: "diwali", label: "Diwali", heading: "Happy Diwali!", teluguHeading: "దీపావళి శుభాకాంక్షలు", accent: "#C8842E", icon: Flame,
    message: "Wishing you and your family a Diwali filled with light, warmth and happiness." },
  { id: "new-year", label: "New Year", heading: "Happy New Year!", accent: "#8A6D2F", icon: Sparkles,
    message: "Wishing you a joyous, prosperous and beautifully designed year ahead." },
  { id: "dussehra", label: "Dussehra", heading: "Happy Dussehra!", accent: "#9C3B33", icon: Flame,
    message: "Wishing you victory over every challenge, this Dussehra and always." },
  { id: "ugadi", label: "Ugadi / Gudi Padwa", heading: "Happy Ugadi!", accent: "#5B7A3A", icon: Leaf,
    message: "Wishing you a bright, fresh start to the new year." },
  { id: "sankranti", label: "Sankranti / Pongal", heading: "Happy Sankranti!", accent: "#C97A25", icon: Sun,
    message: "Wishing you a harvest of happiness and prosperity." },
  { id: "holi", label: "Holi", heading: "Happy Holi!", accent: "#B8903F", holi: true,
    message: "Wishing you a Holi as colourful and joyful as your dreams." },
  { id: "ganesh-chaturthi", label: "Ganesh Chaturthi", heading: "Happy Ganesh Chaturthi!", accent: "#B5502F", icon: Flower2,
    message: "May Lord Ganesha bring happiness, prosperity and new beginnings to your home." },
  { id: "onam", label: "Onam", heading: "Happy Onam!", accent: "#5B7A3A", icon: Flower2,
    message: "Wishing you a prosperous Onam, filled with joy and togetherness." },
  { id: "christmas", label: "Christmas", heading: "Merry Christmas!", accent: "#7A2E2E", icon: Snowflake,
    message: "Wishing you a Christmas filled with warmth, joy and togetherness." },
  { id: "independence-day", label: "Independence Day", heading: "Happy Independence Day!", accent: "#A05A1E", icon: Flag,
    message: "Wishing you a proud and joyful Independence Day." },
  { id: "republic-day", label: "Republic Day", heading: "Happy Republic Day!", accent: "#A05A1E", icon: Flag,
    message: "Wishing you a proud Republic Day." },
  { id: "eid", label: "Eid", heading: "Eid Mubarak!", accent: "#3D7A6E", icon: MoonStar,
    message: "Wishing you and your family peace, happiness and togetherness." },
  { id: "custom", label: "Custom / Other", heading: "", accent: "#B8903F", icon: Sparkles, message: "" },
];

// A faint, large watermark relevant to each division's trade (never more than a hint — the
// occasion's own motif carries the festival, this just signs the card as "this division").
const DIVISION_ICON = { Furniture: Armchair, MAP: PaintRoller, "D&W": DoorOpen };

// A handful of flagship occasions get a real photographed backdrop (AI-generated once, hosted on
// Cloudinary, reused by every admin from then on — no runtime generation, no API cost per card),
// keyed by division slug ("group" for MADIO Group/all divisions). Every other occasion — and any
// division not listed here yet — falls back to the icon-based card below; adding a backdrop for
// another occasion or division is additive, never required.
const BACKDROPS = {
  diwali: {
    Furniture: "https://res.cloudinary.com/clcb9mzx/image/upload/v1794109572/greetings/diwali-furniture.png",
    MAP: "https://res.cloudinary.com/clcb9mzx/image/upload/v1794109688/greetings/diwali-map.png",
    "D&W": "https://res.cloudinary.com/clcb9mzx/image/upload/v1794109705/greetings/diwali-dw.png",
    group: "https://res.cloudinary.com/clcb9mzx/image/upload/v1794109723/greetings/diwali-group.png",
  },
};

const CARD_PX = 380;          // on-screen editing size
const EXPORT_SCALE = 1080 / CARD_PX;   // exported PNG lands at 1080×1080
const HOLI_COLORS = ["#D94F70", "#3F9142", "#E8A13C", "#3A7CA8", "#A24FB0"];

function hexToRgb(hex) {
  const h = (hex || "#0062D2").replace("#", "");
  const n = h.length === 3 ? h.split("").map((c) => c + c).join("") : h.padEnd(6, "0").slice(0, 6);
  return [parseInt(n.slice(0, 2), 16), parseInt(n.slice(2, 4), 16), parseInt(n.slice(4, 6), 16)];
}
/** A deep, readable-on-cream shade of a (possibly pale) color. */
function deepen(hex) {
  const [r, g, b] = hexToRgb(hex);
  const f = 0.55; // how far toward black
  return `rgb(${Math.round(r * (1 - f))}, ${Math.round(g * (1 - f))}, ${Math.round(b * (1 - f))})`;
}
/** The same color, almost white — a soft wash so the card still reads as "this" color without fighting the text. */
function wash(hex, f = 0.93) {
  const [r, g, b] = hexToRgb(hex);
  return `rgb(${Math.round(r + (255 - r) * f)}, ${Math.round(g + (255 - g) * f)}, ${Math.round(b + (255 - b) * f)})`;
}

const GOLD = "#B8903F";

/** A top or bottom decorative strip: Holi gets scattered colour dots, everything else gets the
 * occasion's own icon repeated like a garland border. */
function MotifRow({ occasion, flip = false }) {
  if (occasion.holi) {
    return (
      <div className="flex items-center justify-center gap-3 h-4" aria-hidden="true">
        {HOLI_COLORS.concat(flip ? HOLI_COLORS.slice().reverse() : HOLI_COLORS).slice(0, 7).map((c, i) => (
          <span key={i} className="rounded-full" style={{
            width: 6 + (i % 3) * 2, height: 6 + (i % 3) * 2, background: c, opacity: 0.85,
          }} />
        ))}
      </div>
    );
  }
  const Icon = occasion.icon || Sparkles;
  return (
    <div className="flex items-center justify-center gap-4 h-4" aria-hidden="true">
      {Array.from({ length: 5 }).map((_, i) => <Icon key={i} size={13} style={{ color: occasion.accent }} strokeWidth={1.75} />)}
    </div>
  );
}

/** One division's icon, faint and oversized bottom-right — or, for "all divisions", a small row
 * of every division's icon together, so a Group card still reads as every trade, not no trade. */
function DivisionMark({ division, divisions, color }) {
  if (division) {
    const Icon = DIVISION_ICON[division.slug];
    if (!Icon) return null;
    return (
      <Icon aria-hidden="true" size={140} strokeWidth={1}
        style={{ position: "absolute", right: -24, bottom: -20, color, opacity: 0.1, transform: "rotate(-9deg)" }} />
    );
  }
  const icons = divisions.map((d) => DIVISION_ICON[d.slug]).filter(Boolean);
  if (!icons.length) return null;
  return (
    <div style={{ position: "absolute", right: 16, bottom: 14, display: "flex", gap: 10, opacity: 0.14 }} aria-hidden="true">
      {icons.map((Icon, i) => <Icon key={i} size={30} strokeWidth={1.4} style={{ color }} />)}
    </div>
  );
}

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
  const occasion = OCCASIONS.find((o) => o.id === occasionId) || OCCASIONS[0];
  const groupName = tenant?.display_name && tenant.display_name !== "MADIO CRM" ? tenant.display_name : "MADIO Group";
  const fromName = division ? `Team ${division.name}` : `Team ${groupName}`;
  const brand = division?.brand_color || "#0062D2";
  const logoSrc = division ? divisionLogo(tenant, division, divisions) : companyLogo(tenant);
  const backdropUrl = BACKDROPS[occasionId]?.[division ? division.slug : "group"];

  const pickOccasion = (id) => {
    setOccasionId(id);
    const o = OCCASIONS.find((x) => x.id === id);
    setHeading(o?.heading || "");
    setMessage(o?.message || "");
  };

  // Division and festival both show up in the background: a brand-color wash in one corner, the
  // occasion's own accent washed into the opposite corner — so switching either one visibly changes
  // the card, not just the text on top of it. A flagship occasion with a real photo backdrop skips
  // this entirely — the photo itself already shows the division's trade and the festival's decor.
  const cardStyle = useMemo(() => {
    if (backdropUrl) {
      return { width: CARD_PX, height: CARD_PX, backgroundImage: `url(${backdropUrl})`, backgroundSize: "cover", backgroundPosition: "center" };
    }
    return {
      width: CARD_PX, height: CARD_PX, background:
        `radial-gradient(circle at 88% 8%, ${wash(brand, 0.9)} 0%, transparent 45%),` +
        `radial-gradient(circle at 8% 96%, ${wash(occasion.accent, 0.92)} 0%, transparent 50%),` +
        `#FBF6EC`,
    };
  }, [brand, occasion.accent, backdropUrl]);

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
          <div ref={cardRef} style={cardStyle} className="relative shadow-xl overflow-hidden" data-testid="greet-card">
            {backdropUrl && (
              // Anchors the text to the bottom like a real poster, and guarantees it stays
              // readable over a busy photo regardless of what's behind it — the top stays clear
              // so the photo (which already carries the division and the festival) still shows.
              <div className="absolute inset-0 pointer-events-none" style={{
                background: "linear-gradient(to bottom, rgba(20,14,8,0.05) 0%, rgba(20,14,8,0.2) 42%, rgba(20,14,8,0.88) 100%)",
              }} />
            )}
            <div className="absolute inset-[14px] border pointer-events-none" style={{ borderColor: `${GOLD}8C` }} />
            <div className="absolute top-[6px] left-[6px] w-[22px] h-[22px] border-t-2 border-l-2" style={{ borderColor: GOLD }} />
            <div className="absolute top-[6px] right-[6px] w-[22px] h-[22px] border-t-2 border-r-2" style={{ borderColor: GOLD }} />
            <div className="absolute bottom-[6px] left-[6px] w-[22px] h-[22px] border-b-2 border-l-2" style={{ borderColor: GOLD }} />
            <div className="absolute bottom-[6px] right-[6px] w-[22px] h-[22px] border-b-2 border-r-2" style={{ borderColor: GOLD }} />

            {!backdropUrl && <DivisionMark division={division} divisions={divisions} color={deepen(brand)} />}

            <div className="relative h-full flex flex-col items-center justify-between text-center px-8 py-9">
              <div className="w-full space-y-3">
                {!backdropUrl && <MotifRow occasion={occasion} />}
                {logoSrc ? (
                  <span className={backdropUrl ? "inline-flex bg-white/92 rounded-full px-4 py-2 shadow-sm" : ""}>
                    <img src={logoSrc} alt="" className="h-9 max-w-[180px] object-contain mx-auto" crossOrigin="anonymous" />
                  </span>
                ) : (
                  <div className="font-heading font-bold text-sm tracking-wide" style={{ color: backdropUrl ? "#fff" : deepen(brand) }}>
                    {division ? division.name : groupName}
                  </div>
                )}
              </div>

              <div>
                <div className="font-display italic font-bold text-[30px] leading-tight"
                  style={{ color: backdropUrl ? "#FDF6E8" : deepen(occasion.accent), textShadow: backdropUrl ? "0 2px 10px rgba(0,0,0,0.35)" : "none" }}>
                  {heading || "Warm Wishes"}
                </div>
                {occasion.teluguHeading && (
                  <div className="text-[15px] mt-1" style={{ color: backdropUrl ? "#F2DFAE" : deepen(occasion.accent) }}>
                    {occasion.teluguHeading}
                  </div>
                )}
                <div className="flex items-center justify-center gap-2 my-4">
                  <span className="w-10 h-px" style={{ background: backdropUrl ? "#D8BD7E" : occasion.accent }} />
                  <span className="w-1.5 h-1.5 rotate-45" style={{ background: backdropUrl ? "#D8BD7E" : occasion.accent }} />
                  <span className="w-10 h-px" style={{ background: backdropUrl ? "#D8BD7E" : occasion.accent }} />
                </div>
                <div className="font-display italic text-[14px] leading-relaxed px-2" style={{ color: backdropUrl ? "#F1E9D8" : "#5A5248" }}>
                  {message}
                </div>
              </div>

              <div className="w-full space-y-3">
                <div>
                  <div className="text-[9px] tracking-[0.2em] uppercase" style={{ color: backdropUrl ? "#D9CCAE" : "#8A8275" }}>With warm wishes</div>
                  <div className="font-heading font-bold text-[13px] mt-1" style={{ color: backdropUrl ? "#fff" : deepen(brand) }}>{fromName}</div>
                </div>
                {!backdropUrl && <MotifRow occasion={occasion} flip />}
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
