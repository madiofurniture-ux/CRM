import { useEffect, useState } from "react";
import { Download, Printer, X } from "lucide-react";
import { CompanyLogo } from "@/components/BrandLogo";
import ErrorState from "@/components/ErrorState";
import { Skeleton } from "@/components/ui/skeleton";
import { usePrivacyMode } from "@/context/PrivacyModeContext";
import api, { formatApiError } from "@/lib/api";
import { inrFull, fmtDate } from "@/lib/format";

/**
 * Year end: one financial year's P&L beside the year before (GET /finance/annual-report), the way Tally's comparative
 * P&L and Dynamics 365's financial reports show a prior-year column. The year in progress is compared with the same
 * dates a year earlier. Prints on the letterhead and downloads as CSV for the accountant. docs/ANNUAL_REPORT.md
 */
const field = "px-2.5 py-1.5 rounded-[var(--radius-sm)] border border-[var(--color-border-strong,var(--color-border))] bg-[var(--color-surface)] text-sm outline-none focus:border-[var(--color-primary)]";
const DIVISIONS = ["Furniture", "MAP", "D&W"];

const hidden = (v) => v === null || v === undefined;
const amt = (v) => (hidden(v) ? "••••" : inrFull(v));
const signed = (v) => (hidden(v) ? "" : v === 0 ? "₹0" : `${v < 0 ? "−" : "+"}${inrFull(Math.abs(v))}`);
const pctText = (v) => (hidden(v) ? "" : `${v > 0 ? "+" : ""}${v}%`);

function periodText(d, prev = false) {
  const s = prev ? d.prev_start : d.start;
  const e = prev ? d.prev_end : d.end;
  return `${fmtDate(s)} to ${fmtDate(e)}`;
}

export function annualCsv(d) {
  const cell = (v) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const rows = [
    [`Profit and loss, ${d.label}${d.division ? ` (${d.division})` : ""}, all figures before GST`],
    ["Line", `${d.label} (${d.start} to ${d.end})`, `${d.prev_label} (${d.prev_start} to ${d.prev_end})`, "Change", "Change %"],
    ...d.statement.map((r) => [r.label, r.this_year, r.last_year, r.change, r.change_pct]),
    ["Collected from customers (with GST)", d.collected.this_year, d.collected.last_year, d.collected.change, ""],
    [],
    ["Division", `Revenue ${d.label}`, `Revenue ${d.prev_label}`, `Gross margin ${d.label}`, `Gross margin ${d.prev_label}`],
    ...d.by_division.map((r) => [r.name, r.revenue.this_year, r.revenue.last_year, r.gross_margin.this_year,
      r.gross_margin.last_year]),
    [],
    ["Overhead category", d.label, d.prev_label, "Change"],
    ...d.overheads_by_category.map((r) => [r.name, r.amount.this_year, r.amount.last_year, r.amount.change]),
    [],
    ["Month", "Revenue", "Vendor", "Project expenses", "Overheads", "Salaries", "Incentives", "Net profit"],
    ...d.months.map((m) => [m.label, m.revenue, m.vendor_cost, m.project_expenses, m.overheads, m.salaries,
      m.incentives, m.net_profit]),
  ];
  return rows.map((r) => r.map(cell).join(",")).join("\n");
}

function download(d) {
  const blob = new Blob([annualCsv(d)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `PnL-${d.label.replace(/\s+/g, "-")}${d.division ? `-${d.division.replace(/\W+/g, "")}` : ""}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export default function AnnualReport() {
  const { isOtherHidden } = usePrivacyMode();
  const [fy, setFy] = useState("");
  const [division, setDivision] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [reload, setReload] = useState(0);
  const [printing, setPrinting] = useState(false);

  useEffect(() => {
    let alive = true;
    setError(null);
    setData(null);
    const q = new URLSearchParams({ mask_other: String(isOtherHidden) });
    if (fy) q.set("fy", fy);
    if (division) q.set("division", division);
    api.get(`/finance/annual-report?${q}`, { skipCache: true })
      .then(({ data: d }) => alive && setData(d))
      .catch((e) => alive && setError(e.response?.status === 403
        ? "The year-end report needs Cashbook view on all records."
        : formatApiError(e.response?.data?.detail) || "Could not load the year-end report"));
    return () => { alive = false; };
  }, [fy, division, isOtherHidden, reload]);

  return (
    <div className="space-y-5" data-testid="annual-report">
      <div className="flex flex-wrap items-center gap-2">
        <select className={field} aria-label="Financial year" value={fy || data?.fy || ""} onChange={(e) => setFy(e.target.value)}
                data-testid="annual-fy">
          {(data?.years || []).map((y) => <option key={y.fy} value={y.fy}>{y.label}</option>)}
        </select>
        <select className={field} aria-label="Division" value={division} onChange={(e) => setDivision(e.target.value)}
                data-testid="annual-division">
          <option value="">All divisions</option>
          {DIVISIONS.map((d) => <option key={d}>{d}</option>)}
        </select>
        <div className="ml-auto flex gap-2">
          <button type="button" className="btn-ghost" disabled={!data} onClick={() => download(data)} data-testid="annual-csv">
            <Download size={14} /> Download CSV
          </button>
          <button type="button" className="btn-primary" disabled={!data} onClick={() => setPrinting(true)} data-testid="annual-print">
            <Printer size={14} /> Print / Save PDF
          </button>
        </div>
      </div>

      {error ? <ErrorState hint={error} onRetry={() => setReload((n) => n + 1)} /> : !data ? (
        <Skeleton className="h-64 w-full" />
      ) : (
        <>
          <section className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
            <h3 className="font-heading font-semibold">{data.label} compared with {data.prev_label}</h3>
            <p className="text-xs text-[var(--color-text-muted)] mb-3" data-testid="annual-periods">
              {periodText(data)} against {periodText(data, true)}
              {data.to_date ? ". The year isn't over, so it's compared with the same dates a year earlier." : "."}
            </p>
            <Statement data={data} />
          </section>

          <div className="grid gap-4 lg:grid-cols-2">
            <section className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
              <h3 className="font-heading font-semibold mb-3">By division</h3>
              <Compare rows={data.by_division} fields={[["revenue", "Revenue"], ["gross_margin", "Gross margin"]]}
                       labels={[data.label, data.prev_label]} empty="No sales in either year." />
            </section>
            <section className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
              <h3 className="font-heading font-semibold mb-3">Overheads by category</h3>
              <Compare rows={data.overheads_by_category} fields={[["amount", "Amount"]]} labels={[data.label, data.prev_label]}
                       empty={data.masked ? "Hidden in privacy mode." : "No overheads in either year."} />
            </section>
          </div>
        </>
      )}
      {printing && data && <PrintView data={data} onClose={() => setPrinting(false)} />}
    </div>
  );
}

function Statement({ data }) {
  const th = "py-2 pr-3 font-medium";
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm" data-testid="annual-statement">
        <thead className="text-xs text-[var(--color-text-muted)] border-b border-[var(--color-border)]">
          <tr>
            <th className={`${th} text-left`}>Line</th>
            <th className={`${th} text-right`}>{data.label}</th>
            <th className={`${th} text-right`}>{data.prev_label}</th>
            <th className={`${th} text-right`}>Change</th>
            <th className={`${th} text-right`}>%</th>
          </tr>
        </thead>
        <tbody>
          {data.statement.map((r) => (
            <tr key={r.key} data-testid={`annual-${r.key}`}
                className={`border-b border-[var(--color-border)] last:border-0 ${r.kind === "total" ? "font-semibold" : ""}`}>
              <td className="py-2 pr-3">{r.kind === "cost" ? <span className="text-[var(--color-text-muted)]">less </span> : null}{r.label}</td>
              <td className="py-2 pr-3 text-right tabular-nums">{amt(r.this_year)}</td>
              <td className="py-2 pr-3 text-right tabular-nums">{amt(r.last_year)}</td>
              <td className="py-2 pr-3 text-right tabular-nums">{signed(r.change)}</td>
              <td className="py-2 pr-3 text-right tabular-nums text-[var(--color-text-muted)]">{pctText(r.change_pct)}</td>
            </tr>
          ))}
          <tr className="text-[var(--color-text-muted)]" data-testid="annual-collected">
            <td className="pt-3 pr-3">Collected from customers (with GST)</td>
            <td className="pt-3 pr-3 text-right tabular-nums">{amt(data.collected.this_year)}</td>
            <td className="pt-3 pr-3 text-right tabular-nums">{amt(data.collected.last_year)}</td>
            <td className="pt-3 pr-3 text-right tabular-nums">{signed(data.collected.change)}</td>
            <td />
          </tr>
        </tbody>
      </table>
    </div>
  );
}

function Compare({ rows, fields, labels, empty }) {
  if (!rows.length) return <p className="text-sm text-[var(--color-text-muted)]">{empty}</p>;
  const th = "py-2 pr-3 font-medium text-right";
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-xs text-[var(--color-text-muted)] border-b border-[var(--color-border)]">
          <tr>
            <th className="py-2 pr-3 font-medium text-left">Name</th>
            {fields.map(([f, l]) => [
              <th key={`${f}-c`} className={th}>{l} {labels[0]}</th>,
              <th key={`${f}-p`} className={th}>{labels[1]}</th>,
            ])}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name} className="border-b border-[var(--color-border)] last:border-0">
              <td className="py-2 pr-3">{r.name}</td>
              {fields.map(([f]) => [
                <td key={`${f}-c`} className="py-2 pr-3 text-right tabular-nums">{amt(r[f].this_year)}</td>,
                <td key={`${f}-p`} className="py-2 pr-3 text-right tabular-nums text-[var(--color-text-muted)]">{amt(r[f].last_year)}</td>,
              ])}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PrintView({ data, onClose }) {
  const [office, setOffice] = useState({});
  useEffect(() => {
    document.body.classList.add("printing");
    api.get("/settings/office").then((r) => setOffice(r.data || {})).catch(() => {});
    return () => document.body.classList.remove("printing");
  }, []);
  return (
    <div className="fixed inset-0 bg-white z-[60] overflow-auto print-view" data-testid="annual-print-view">
      <div className="no-print sticky top-0 bg-white border-b border-[var(--color-border)] px-4 py-2 flex gap-2 justify-end z-10">
        <button type="button" onClick={onClose} className="btn-ghost" data-testid="annual-print-close"><X size={14} /> Close</button>
        <button type="button" onClick={() => window.print()} className="btn-primary"><Printer size={14} /> Print / Save PDF</button>
      </div>
      <div className="max-w-4xl mx-auto p-8 print:p-0" id="print-area">
        <div className="flex justify-between items-start mb-6">
          <div>
            <div className="mb-3"><CompanyLogo className="h-12" /></div>
            <div className="font-heading font-bold text-xl text-[var(--ink)]">{office.legal_name || office.name}</div>
            <div className="text-sm text-[var(--ink-2)]">{[office.address, office.pincode].filter(Boolean).join(" - ")}</div>
            {office.gstin && <div className="text-xs font-mono text-[var(--ink-3)] mt-1">GSTIN: {office.gstin}</div>}
          </div>
          <div className="text-right">
            <div className="text-[10px] uppercase tracking-widest text-[var(--ink-3)] font-semibold">Profit and loss</div>
            <div className="text-sm font-semibold text-[var(--ink)] mt-1">{data.label}{data.division ? ` · ${data.division}` : ""}</div>
            <div className="text-xs text-[var(--ink-2)]">{periodText(data)}</div>
            <div className="text-xs text-[var(--ink-3)]">compared with {periodText(data, true)}</div>
          </div>
        </div>
        <Statement data={data} />
        <p className="text-xs text-[var(--ink-3)] mt-4">
          All figures are before GST, except money collected from customers. Taken from the CRM's sales orders,
          committed purchase orders and vendor orders, approved wallet spend, petty cash, paid payroll and approved
          incentives.{data.masked ? " Expenses and profit are hidden in privacy mode." : ""}
        </p>
      </div>
    </div>
  );
}
