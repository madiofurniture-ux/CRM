import { useCallback, useEffect, useState } from "react";
import { KeyRound, RefreshCw, AlertTriangle, CheckCircle2, Copy, Download, MonitorDown, Zap } from "lucide-react";
import api, { API, formatApiError } from "@/lib/api";
import { fmtDateTime, fmtRelativeDateTime } from "@/lib/format";
import { toast } from "sonner";

const KIND_LABEL = {
  stock_items: "Stock items", ledgers: "Customer ledgers", vendor_ledgers: "Supplier ledgers",
  sales_vouchers: "Sales invoices", receipts: "Receipts", purchase_vouchers: "Purchase bills",
  cash_bank_ledgers: "Bank & cash ledgers", money_vouchers: "Payments, receipts & transfers (wallets)",
};
const SETUP_FILES = "/downloads/tally-connector";

/** The CRM API address the connector posts to: the backend when the site calls it directly, else this website,
 * whose /api forwards to it. */
function crmUrl() {
  return /^https?:\/\//.test(API) ? API.replace(/\/api$/, "") : window.location.origin;
}

/** Finance → Tally: the live link to the office-PC connector (online / Tally open), its one-click Windows setup, key,
 * "Refresh now" and the import log. docs/TALLY_CONNECTOR.md */
export default function TallyConnectorPanel() {
  const [status, setStatus] = useState(null);
  const [imports, setImports] = useState([]);
  const [newKey, setNewKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [showLog, setShowLog] = useState(false);
  const [setup, setSetup] = useState(false);
  const [company, setCompany] = useState("");

  const load = useCallback(() => {
    api.get("/finance/tally/connector", { skipCache: true }).then(({ data }) => setStatus(data)).catch(() => setStatus(null));
    api.get("/finance/tally/imports?limit=50", { skipCache: true }).then(({ data }) => setImports(data || [])).catch(() => setImports([]));
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 30000);              // live: the status follows the connector's heartbeat
    return () => clearInterval(t);
  }, [load]);

  const issueKey = async () => {
    const { data } = await api.post("/finance/tally/connector-key");
    return data.key;
  };

  const generate = async () => {
    if (status?.key && !window.confirm("Generate a new key? The connector stops working until its settings get the new key.")) return;
    setBusy(true);
    try { setNewKey(await issueKey()); load(); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't generate a key"); }
    finally { setBusy(false); }
  };

  /** One file for the Tally computer: the setup script with this company's CRM address and a fresh key filled in.
   * `update` leaves the key out: the setup then installs the newest connector and keeps the key already on that
   * computer, so no new key is made (making one needs the Cashbook approve grant; updating only needs to see this page). */
  const downloadSetup = async (update = false) => {
    if (!update && status?.key && !window.confirm("This makes a new connector key: a connector already installed stops until this setup runs on it. Continue?")) return;
    setBusy(true);
    try {
      const res = await fetch(`${SETUP_FILES}/install_windows.bat`, { cache: "no-store" });
      const template = res.ok ? await res.text() : "";
      if (!template.includes("__CONNECTOR_KEY__")) throw new Error("The setup file isn't on this website yet");
      const fill = { __CRM_URL__: crmUrl(), __DOWNLOAD_URL__: `${window.location.origin}${SETUP_FILES}/madio_tally_connector.py` };
      if (!update) Object.assign(fill, { __CONNECTOR_KEY__: await issueKey(), __COMPANY__: company.trim().replace(/'/g, "''") });
      const text = Object.entries(fill).reduce((t, [k, v]) => t.split(`'${k}'`).join(`'${v}'`), template)
        .replace(/\r?\n/g, "\r\n");
      const url = URL.createObjectURL(new Blob([text], { type: "application/octet-stream" }));
      const a = Object.assign(document.createElement("a"), { href: url, download: update ? "MADIO-Tally-Update.bat" : "MADIO-Tally-Setup.bat" });
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
      setSetup(false);
      toast.success(update ? "Update downloaded: run it on the Tally computer" : "Setup downloaded: run it on the Tally computer");
      load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || e.message || "Couldn't make the setup file");
    } finally { setBusy(false); }
  };

  const syncNow = async () => {
    try { await api.post("/finance/tally/sync-now"); toast.success("Asked the connector for a full refresh"); load(); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't ask for a refresh"); }
  };

  const copy = async () => {
    try { await navigator.clipboard.writeText(newKey); toast.success("Key copied"); }
    catch { toast.error("Copy failed; select the key and copy it manually"); }
  };

  const last = status?.last_imports || {};
  const live = status?.live;
  const isLive = !!live?.last_heartbeat_at;
  return (
    <section className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-4 mb-4" data-testid="tally-connector">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-heading font-semibold">Tally live link</h2>
          <p className="text-xs text-[var(--ink-3)] max-w-xl">
            The MADIO Tally Connector on the Tally computer watches Tally every minute and sends what changed: stock,
            customer and supplier ledgers, sales, receipts and purchase bills. CRM stock stays the stock of record;
            Tally's figure shows beside it in Inventory.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-ghost text-sm" onClick={load}><RefreshCw size={13} /> Check</button>
          {isLive && (
            <button type="button" className="btn-ghost text-sm" onClick={syncNow} disabled={!live.connector_online} data-testid="tally-sync-now">
              <Zap size={13} /> Refresh now
            </button>
          )}
          {status?.key && (
            <button type="button" className={`${live?.outdated ? "btn-primary" : "btn-ghost"} text-sm disabled:opacity-60`}
                    onClick={() => downloadSetup(true)} disabled={busy} data-testid="tally-update-download"
                    title="Installs the newest connector on the Tally computer and keeps its key: no new key is made">
              <Download size={13} /> Update connector
            </button>
          )}
          <button type="button" className={`${status?.key ? "btn-ghost" : "btn-primary"} text-sm disabled:opacity-60`} onClick={() => setSetup((v) => !v)} disabled={busy}
                  data-testid="tally-setup-open">
            <MonitorDown size={13} /> {status?.key ? "Set up again" : "Set up on the Tally computer"}
          </button>
        </div>
      </div>

      {setup && (
        <div className="mt-3 p-3 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] text-sm space-y-2" data-testid="tally-setup">
          <ol className="list-decimal ml-5 space-y-1 text-xs text-[var(--ink-2)]">
            <li>In Tally: Help (F1) → Settings → Connectivity → TallyPrime acts as <b>Both</b>, port <b>9000</b>. Keep the company open.</li>
            <li>Download the setup below <b>on the Tally computer</b> (or copy it there) and double-click it. It installs Python if needed,
              starts the connector and makes it start with Windows. No administrator rights needed.</li>
            <li>Delete the downloaded file afterwards: it holds the connector key.</li>
          </ol>
          <div className="flex flex-wrap items-center gap-2">
            <input className="px-2 py-1.5 text-sm rounded-lg border border-[var(--border)] bg-white flex-1 min-w-[220px]" value={company} onChange={(e) => setCompany(e.target.value)}
                   placeholder="Company name exactly as in Tally (blank = the one open)" aria-label="Tally company name" />
            <button type="button" className="btn-primary text-sm disabled:opacity-60" onClick={() => downloadSetup(false)} disabled={busy} data-testid="tally-setup-download">
              <Download size={13} /> Download setup
            </button>
          </div>
          <div className="text-xs text-[var(--ink-3)]">
            Setting it up by hand instead?{" "}
            <button type="button" className="underline" onClick={generate} disabled={busy} data-testid="tally-key-generate">
              <KeyRound size={11} className="inline" /> {status?.key ? "New connector key" : "Generate connector key"}
            </button>{" "}and follow docs/TALLY_CONNECTOR.md.
          </div>
        </div>
      )}

      {newKey && (
        <div className="mt-3 p-3 rounded-lg border border-[var(--warn,#d97706)] bg-[var(--warn-soft,#fffbeb)]" data-testid="tally-key-shown">
          <div className="text-sm font-medium mb-1">Copy this key into the connector's tally_connector.ini now. It won't be shown again.</div>
          <div className="flex gap-2 items-center">
            <code className="flex-1 text-xs break-all bg-white rounded px-2 py-1 border">{newKey}</code>
            <button type="button" className="btn-ghost text-xs" onClick={copy}><Copy size={12} /> Copy</button>
            <button type="button" className="btn-ghost text-xs" onClick={() => setNewKey("")}>Done</button>
          </div>
        </div>
      )}

      <div className="mt-3 text-sm flex flex-wrap items-center gap-x-4 gap-y-2" data-testid="tally-live-status">
        {!status?.key ? (
          <span className="text-[var(--ink-3)]">Not set up yet: “Set up on the Tally computer”.</span>
        ) : isLive ? (
          <>
            <Dot ok={live.connector_online} label={live.connector_online ? `Connector online${live.host ? ` · ${live.host}` : ""}`
              : `Connector offline since ${fmtRelativeDateTime(live.last_heartbeat_at)}`} testid="tally-connector-state" />
            <Dot ok={live.tally_online} label={live.tally_online ? `Tally open · ${live.company}`
              : live.connector_online ? (live.tally_error || "Tally not reachable") : "Tally: unknown"} testid="tally-state" />
            {live.last_sync?.at && (
              <span className={`text-xs ${live.last_sync.ok ? "text-[var(--ink-3)]" : "text-[var(--danger)]"}`}>
                {live.last_sync.ok ? "Last refresh" : "Last refresh failed"} {fmtDateTime(live.last_sync.at)}
                {live.last_sync.error ? `: ${live.last_sync.error}` : ""}
              </span>
            )}
            {status.sync_requested && <span className="text-xs text-[var(--ink-3)]">Refresh asked for…</span>}
            {live.outdated && (
              <span className="inline-flex items-center gap-1 text-xs text-[var(--danger)]" data-testid="tally-connector-outdated">
                <AlertTriangle size={13} /> Connector {live.version} on the Tally computer is out of date (latest {live.latest_version}):
                press “Update connector” and run the downloaded file on that computer.
              </span>
            )}
          </>
        ) : status.stale ? (
          <span className="inline-flex items-center gap-1 text-[var(--danger)]"><AlertTriangle size={14} />
            {status.last_import_at ? `Nothing from Tally since ${fmtDateTime(status.last_import_at)}. Is Tally open and the connector running?` : "Key issued; waiting for the connector."}
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 text-[var(--success,#15803d)]"><CheckCircle2 size={14} /> Last refresh {fmtDateTime(status.last_import_at)}
            <span className="text-xs text-[var(--ink-3)]">(scheduled connector: run the setup again for the live link)</span></span>
        )}
        {status?.key && <span className="text-xs text-[var(--ink-3)] font-mono">key {status.key.prefix}…</span>}
      </div>

      {Object.keys(last).length > 0 && (
        <div className="mt-3 grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2">
          {Object.keys(KIND_LABEL).map((k) => last[k] && (
            <div key={k} className="rounded-lg bg-[var(--surface-2)] p-2 text-xs">
              <div className="font-semibold text-[var(--ink)]">{KIND_LABEL[k]}</div>
              <div className="text-[var(--ink-3)]">{last[k].created} new · {last[k].updated} updated</div>
              {last[k].error_count > 0 && <div className="text-[var(--danger)]">{last[k].error_count} not imported</div>}
            </div>
          ))}
        </div>
      )}

      {imports.length > 0 && (
        <div className="mt-3">
          <button type="button" className="text-xs text-[var(--brand)] underline" onClick={() => setShowLog((v) => !v)}
                  data-testid="tally-import-log-toggle">
            {showLog ? "Hide import log" : `Import log (${imports.length})`}
          </button>
          {showLog && (
            <div className="mt-2 overflow-x-auto">
              <table className="w-full text-xs">
                <thead><tr className="text-left text-[var(--ink-3)]"><th className="py-1 pr-3">When</th><th className="pr-3">What</th><th className="pr-3">New</th><th className="pr-3">Updated</th><th>Problems</th></tr></thead>
                <tbody>
                  {imports.map((r) => (
                    <tr key={r.id} className="border-t border-[var(--border-light)] align-top">
                      <td className="py-1 pr-3 whitespace-nowrap">{fmtDateTime(r.at)}</td>
                      <td className="pr-3">{KIND_LABEL[r.kind] || r.kind}</td>
                      <td className="pr-3">{r.created}</td>
                      <td className="pr-3">{r.updated}</td>
                      <td className="text-[var(--danger)]">{(r.errors || []).slice(0, 3).join(" · ")}{r.error_count > 3 ? ` (+${r.error_count - 3} more)` : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function Dot({ ok, label, testid }) {
  return (
    <span className="inline-flex items-center gap-1.5" data-testid={testid} data-ok={ok ? "yes" : "no"}>
      <span className={`inline-block w-2.5 h-2.5 rounded-full ${ok ? "bg-emerald-500" : "bg-red-500"}`} />
      <span className={ok ? "" : "text-[var(--danger)]"}>{label}</span>
    </span>
  );
}
