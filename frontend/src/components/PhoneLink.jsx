import { displayPhone, telHref } from "@/lib/phone";

/**
 * A phone number shown the one way everywhere ("+91 98765 43210", docs/PHONE_NUMBERS.md) and dialled with its country
 * code (tel:+919876543210), as Salesforce's click-to-call phone fields. A number that can't be read is shown as stored.
 * `children` replaces the shown text (say an icon), the link stays the same.
 */
export default function PhoneLink({ phone, code, className = "", title, testId, children, ...rest }) {
  if (!String(phone ?? "").trim()) return null;
  const shown = displayPhone(phone, code || "+91");
  return (
    <a href={telHref(phone, code || "+91")} className={className} title={title || `Call ${shown}`} data-testid={testId}
       onClick={(e) => e.stopPropagation()} {...rest}>
      {children ?? shown}
    </a>
  );
}

/** The number as text only ("+91 98765 43210"), for places that aren't links. */
export function PhoneText({ phone, code }) {
  return <>{displayPhone(phone, code || "+91")}</>;
}
