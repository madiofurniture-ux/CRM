import { useEffect, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { Package, ShoppingBag } from "lucide-react";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { readScanPref, saveScanPref, scanTarget } from "@/lib/scanTarget";

/**
 * A price tag's QR code (…/scan/<code>), opened with the phone's own camera or the Inventory Scan button.
 * Sales staff land in Store Walk with the product added; store staff on the stock item's page; someone who does
 * both picks once (and can keep that choice on this phone). docs/PRICE_TAGS.md "Where a scan opens".
 */
export default function ScanTag() {
  const { code: raw = "" } = useParams();
  const code = String(raw).trim();
  const { canAccess } = useAuth();
  const canQuote = canAccess("quotes");
  const canStock = canAccess("inventory");
  const [itemId, setItemId] = useState(canStock ? null : "");
  const [remember, setRemember] = useState(false);
  const [picked, setPicked] = useState("");

  useEffect(() => {
    if (!canStock || !code) { setItemId(""); return; }
    api.get(`/inventory/by-code?code=${encodeURIComponent(code)}`, { skipCache: true })
      .then(({ data }) => setItemId(data?.id || ""))
      .catch(() => setItemId(""));
  }, [code, canStock]);

  const walk = `/quotes/walk?add=${encodeURIComponent(code)}`;
  if (itemId === null) return <div className="p-10 text-center text-sm text-[var(--ink-2)]">Looking up {code}…</div>;
  const target = picked || scanTarget({ canQuote, canStock, itemId, saved: readScanPref() });
  if (target === "quote") return <Navigate to={walk} replace />;
  if (target === "stock") return <Navigate to={`/inventory/${itemId}`} replace />;

  const box = "max-w-sm mx-auto p-6 space-y-4 text-center";
  if (target === "none") {
    return <div className={box} data-testid="scan-none"><p className="text-sm">Your account can't open quotations or stock, so this tag can't be opened here.</p></div>;
  }
  if (target === "missing") {
    return (
      <div className={box} data-testid="scan-missing">
        <p className="text-sm">No stock item has the code <b>{code}</b>.</p>
        <Link to="/inventory" className="btn-ghost inline-flex">Open Inventory</Link>
      </div>
    );
  }
  const go = (t) => { if (remember) saveScanPref(t); setPicked(t); };
  const btn = "w-full py-3 rounded-xl font-semibold flex items-center justify-center gap-2 border";
  return (
    <div className={box} data-testid="scan-choose">
      <h1 className="text-base font-semibold">{code}</h1>
      <button type="button" className={`${btn} bg-[var(--brand)] text-white border-[var(--brand)]`} onClick={() => go("stock")} data-testid="scan-open-item">
        <Package size={18} /> Open the stock item
      </button>
      <button type="button" className={btn} onClick={() => go("quote")} data-testid="scan-add-quote">
        <ShoppingBag size={18} /> Add to a quotation
      </button>
      <label className="text-xs text-[var(--ink-2)] flex items-center justify-center gap-1.5">
        <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} data-testid="scan-remember" />
        Always do this on this phone
      </label>
    </div>
  );
}
