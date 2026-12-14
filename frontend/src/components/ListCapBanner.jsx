import { useLocation } from "react-router-dom";
import { AlertTriangle } from "lucide-react";
import { useListCaps } from "@/lib/listCap";

const count = (n) => Number(n || 0).toLocaleString("en-IN");

/**
 * Says so when a list on this screen stopped at the server's limit (lib/listCap.js, backend/list_cap.py), instead of
 * the list quietly ending. Mounted once in Layout, above every page, so every list read through api.js is covered.
 * Salesforce and Dynamics 365 never cut a list without saying so either.
 */
export default function ListCapBanner() {
  const { pathname } = useLocation();
  const caps = useListCaps(pathname);
  if (!caps.length) return null;
  return (
    <div
      role="status"
      data-testid="list-cap-banner"
      className="mx-3 mt-3 mb-1 flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900"
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div>
        {caps.map((c) => (
          <p key={c.key} data-testid={`list-cap-${c.name.replace(/\s+/g, "-")}`}>
            Showing the first {count(c.limit)} {c.name} in this list&apos;s order. The rest aren&apos;t loaded here, so
            this page&apos;s search and filters won&apos;t find them.
          </p>
        ))}
      </div>
    </div>
  );
}
