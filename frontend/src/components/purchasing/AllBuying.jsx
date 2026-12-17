import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ClipboardSignature, Factory, Plus } from "lucide-react";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { NAV } from "@/lib/nav";
import { inrFull, fmtDate } from "@/lib/format";
import StageBadge from "@/components/StageBadge";
import { usePrivacyMode } from "@/context/PrivacyModeContext";
import { KINDS, mergeBuying, filterBuying } from "@/lib/allBuying";

const KIND_LABEL = Object.fromEntries(KINDS.map((k) => [k.id, k.label]));
const navItem = (id) => NAV.find((n) => n.id === id);

/**
 * Purchase Orders → All buying (lib/allBuying.js): purchase orders, vendor orders and vendor quote requests in one
 * list. Vendor orders and quote requests show only to people who can open them; amounts follow the audit rule.
 */
export default function AllBuying({ pos = [] }) {
  const nav = useNavigate();
  const { canOpen, canAccess, hasSpecial } = useAuth();
  const open = (id) => { const item = navItem(id); return !!item && (canOpen ? canOpen(item) : canAccess(item.perm || item.id)); };
  const seeVendorOrders = open("manufacturer-orders");
  const seeQuotes = open("procurement");
  const { isOtherHidden } = usePrivacyMode();
  // Cash only for view_cash holders who have the privacy switch off; the server masks it for everyone else anyway.
  const canSeeCash = !!hasSpecial?.("view_cash") && !isOtherHidden;
  const [vos, setVos] = useState([]);
  const [rfqs, setRfqs] = useState([]);
  const [kind, setKind] = useState("all");
  const [term, setTerm] = useState("");

  useEffect(() => {
    if (seeVendorOrders) {
      api.get(`/manufacturer-orders?mask_other=${String(!canSeeCash)}`, { skipCache: true })
        .then(({ data }) => setVos(Array.isArray(data) ? data : [])).catch(() => setVos([]));
    }
    if (seeQuotes) {
      api.get("/vendor-rfqs", { skipCache: true })
        .then(({ data }) => setRfqs(Array.isArray(data) ? data : [])).catch(() => setRfqs([]));
    }
  }, [seeVendorOrders, seeQuotes, canSeeCash]);

  const rows = useMemo(() => mergeBuying({ pos, vos, rfqs }, { canSeeCash }), [pos, vos, rfqs, canSeeCash]);
  const shown = useMemo(() => filterBuying(rows, kind, term), [rows, kind, term]);
  const kinds = KINDS.filter((k) => k.id === "po" || (k.id === "vo" && seeVendorOrders) || (k.id === "rfq" && seeQuotes));

  return (
    <div data-testid="all-buying">
      <div className="flex flex-wrap items-center gap-2 mb-4">
        <input placeholder="Search number, vendor or site…" value={term} onChange={(e) => setTerm(e.target.value)}
          className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm outline-none focus:border-[var(--brand)] w-full sm:w-72"
          data-testid="all-buying-search" />
        <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Show"
          className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm" data-testid="all-buying-kind">
          <option value="all">Everything</option>
          {kinds.map((k) => <option key={k.id} value={k.id}>{k.label}s</option>)}
        </select>
        <div className="flex flex-wrap gap-2 sm:ml-auto">
          {seeVendorOrders && (
            <Link to="/manufacturer-orders?new=1" className="btn-ghost text-sm" data-testid="all-buying-new-vo">
              <Factory size={15} /> New vendor order
            </Link>
          )}
          {seeQuotes && (
            <Link to="/procurement" className="btn-ghost text-sm" data-testid="all-buying-new-rfq">
              <ClipboardSignature size={15} /> Ask vendors to quote
            </Link>
          )}
        </div>
      </div>

      <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-[var(--surface-2)] text-[var(--ink-2)] text-xs">
              <tr>
                <th className="text-left px-4 py-2.5 font-medium">Number</th>
                <th className="text-left px-4 py-2.5 font-medium">Kind</th>
                <th className="text-left px-4 py-2.5 font-medium">Date</th>
                <th className="text-left px-4 py-2.5 font-medium">Vendor</th>
                <th className="text-left px-4 py-2.5 font-medium">Site or subject</th>
                <th className="text-right px-4 py-2.5 font-medium">Value</th>
                <th className="text-left px-4 py-2.5 font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={`${r.kind}-${r.id}`} onClick={() => nav(r.to)} data-testid={`all-buying-${r.kind}-${r.id}`}
                  className="border-t border-[var(--border-light)] hover:bg-[var(--surface-2)]/50 cursor-pointer">
                  <td className="px-4 py-3 font-mono text-xs font-semibold">{r.no || "—"}</td>
                  <td className="px-4 py-3 text-xs text-[var(--ink-2)]">{KIND_LABEL[r.kind]}</td>
                  <td className="px-4 py-3 text-[var(--ink-2)]">{r.date ? fmtDate(r.date) : "—"}</td>
                  <td className="px-4 py-3">{r.vendor || "—"}</td>
                  <td className="px-4 py-3 text-[var(--ink-2)] text-xs">{r.about || "—"}</td>
                  <td className="px-4 py-3 text-right font-mono">{r.amount == null ? "—" : inrFull(r.amount)}</td>
                  <td className="px-4 py-3"><StageBadge stage={r.status} /></td>
                </tr>
              ))}
              {shown.length === 0 && (
                <tr><td colSpan={7} className="text-center py-12 text-[var(--ink-3)]">Nothing to show</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
      {kinds.length > 1 && (
        <p className="text-xs text-[var(--ink-3)] mt-2 flex items-center gap-1">
          <Plus size={12} /> Each record opens its own page. New purchase orders start from New PO above.
        </p>
      )}
    </div>
  );
}
