import { useEffect, useState } from "react";
import { Link2, Loader2, RefreshCw, UserPlus } from "lucide-react";
import { toast } from "sonner";
import Topbar from "@/components/Topbar";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";
import { displayPhone } from "@/lib/phone";

/**
 * Admin → Data check: are the loaded leads and walk-ins tied to their customer card and to the architect who
 * referred them? Shows the gaps; "Link everything" fills the empty links (never changes an existing one) and can
 * add Architects cards for "Ar. …" references nobody matches. docs/DATA_CHECK.md
 */
export default function DataCheck() {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [pick, setPick] = useState({});          // unmatched architect name -> add a card for it
  const [done, setDone] = useState(null);

  const load = () => api.get("/admin/data-check", { skipCache: true })
    .then(({ data }) => setData(data))
    .catch((e) => toast.error(formatApiError(e.response?.data?.detail) || "Couldn't run the check"));
  useEffect(() => { load(); }, []);

  const fix = async () => {
    setBusy(true);
    try {
      const create = Object.keys(pick).filter((k) => pick[k]);
      const { data: res } = await api.post("/admin/data-check/fix", { create_architects: create }, { timeout: 300000 });
      setData(res.report);
      setDone(res.done);
      setPick({});
      toast.success("Links filled in");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't link the records");
    } finally { setBusy(false); }
  };

  const s = data?.summary;
  return (
    <>
      <Topbar title="Data check" subtitle="Leads and walk-ins tied to their customer and architect"
        actions={
          <div className="flex items-center gap-2">
            <button type="button" className="btn-ghost text-sm" onClick={load} disabled={busy}><RefreshCw size={15} /> Check again</button>
            <button type="button" className="btn-primary text-sm disabled:opacity-60" onClick={fix} disabled={busy || !data} data-testid="data-check-fix">
              {busy ? <Loader2 size={15} className="animate-spin" /> : <Link2 size={15} />} Link everything
            </button>
          </div>
        } />
      <div className="p-4 sm:p-6 space-y-6" data-testid="data-check-page">
        {!data ? <div className="flex justify-center p-10"><Loader2 className="animate-spin" /></div> : (
          <>
            {done && (
              <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900" data-testid="data-check-done">
                <b>Done.</b>{" "}
                {[...Object.entries(done.customer_links || {}), ...Object.entries(done.architect_links || {}).map(([k, v]) => [`${k} linked to an architect`, v]),
                  ...Object.entries(done.walk_in_links || {}), ...Object.entries(done.contacts || {})]
                  .filter(([, v]) => v).map(([k, v]) => `${v} ${k}`).join(" · ") || "Nothing needed linking."}
                {done.architects_created ? ` · ${done.architects_created} architect card(s) added` : ""}
                {done.leads_filled_from_walk_ins ? ` · ${done.leads_filled_from_walk_ins} lead(s) filled from their walk-in` : ""}
                {done.architects_skipped?.length ? (
                  <div className="mt-1 text-amber-900" data-testid="data-check-skipped">
                    Not added (would be a duplicate): {done.architects_skipped.map((x) => `${x.name} (${x.why})`).join(" · ")}
                  </div>
                ) : null}
              </div>
            )}
            <MistakenOrdersTool />
            <PhoneNumbersTool />
            <QuoteLeadsTool />
            <SplitReceiptsTool />
            <IntegrityTool />
            <ValidatorsTool />
            <VendorOrderMergeTool />
            <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
              <Stat label="Leads with a customer card" value={`${s.leads.with_customer} / ${s.leads.total}`}
                sub={[s.leads.linkable_now ? `${s.leads.linkable_now} can be linked now` : "all linkable ones are linked",
                  s.leads.unreadable_phone ? `${s.leads.unreadable_phone} with a phone that can't be read` : "",
                  s.leads.other_number ? `${s.leads.other_number} on another customer's other number` : ""].filter(Boolean).join(" · ")} />
              <Stat label="Leads with their architect" value={s.leads.with_architect}
                sub={s.leads.architect_linkable ? `${s.leads.architect_linkable} more can be linked` : "nothing more to link"} />
              <Stat label="Walk-ins with their architect" value={`${s.visitors.with_architect} / ${s.visitors.total}`}
                sub={s.visitors.architect_linkable ? `${s.visitors.architect_linkable} more can be linked` : "nothing more to link"} />
              <Stat label="Walk-ins tied to their lead" value={s.visitors.with_lead ?? 0}
                sub={[s.visitors.lead_linkable ? `${s.visitors.lead_linkable} more can be linked` : "nothing more to link",
                  s.visitors.lead_by_hand ? `${s.visitors.lead_by_hand} to link by hand` : ""].filter(Boolean).join(" · ")} />
              <Stat label="Walk-ins with a contact card" value={`${s.visitors.with_contact ?? 0} / ${s.visitors.total}`}
                sub={[s.visitors.contact_linkable ? `${s.visitors.contact_linkable} can get one now` : "all that can have one",
                  s.visitors.contact_left ? `${s.visitors.contact_left} need fixing first` : ""].filter(Boolean).join(" · ")} />
              <Stat label="Projects with their architect" value={`${s.projects.with_architect} / ${s.projects.total}`}
                sub={s.projects.architect_linkable ? `${s.projects.architect_linkable} more can be linked` : "nothing more to link"} />
            </div>

            <Section title={`Leads missing what their walk-in told us (${data.visitor_fills_count || 0})`}
              empty="Every lead made from a walk-in has the walk-in's details."
              note="Location, reference, requirement, who attended them, notes … copied from the walk-in into the fields the lead has empty. Nothing already on a lead is changed.">
              {(data.visitor_fills || []).map((x) => (
                <Row key={x.lead_id} left={x.name}
                  right={<span data-testid={`visitor-fill-${x.lead_id}`}>{Object.keys(x.fields).filter((k) => !["reference_type", "reference_id", "assigned_to_id", "remarks"].includes(k))
                    .map((k) => k.replace(/_/g, " ").replace("remarks history", "notes")).join(", ")}</span>} />
              ))}
            </Section>

            <Section title={`Architect links to make (${data.architect_links.length}${data.architect_links.length === 50 ? "+" : ""})`}
              empty="Every reference that names an architect is linked.">
              {data.architect_links.map((x) => (
                <Row key={`${x.collection}-${x.id}`} left={<><span className="text-xs uppercase text-[var(--ink-3)] mr-2">{x.collection}</span>{x.name}</>}
                  right={<>{x.reference ? <>“{x.reference}” → </> : null}<b>{x.architect}</b>
                    <span className="text-[var(--ink-3)]"> · {x.why}</span></>} />
              ))}
            </Section>

            <Section title={`Architect references to choose by hand (${(data.ambiguous_architects || []).length})`}
              empty="Every architect reference points at one architect or none."
              note="Several architects fit, or only part of a name was written. Left unlinked on purpose: open the record and pick the right architect. These are never added as new cards.">
              {(data.ambiguous_architects || []).map((g) => (
                <Row key={g.reference} left={<><b>“{g.reference}”</b> <span className="text-xs text-[var(--ink-3)]">{g.count} record(s): {g.records.map((r) => r.name).join(", ")}</span></>}
                  right={<span data-testid={`ambiguous-${g.reference}`}>could be {g.candidates.map((c) => c.name + (c.firm ? ` (${c.firm})` : "")).join(" or ")}</span>} />
              ))}
            </Section>

            <Section title={`Referred by an architect who isn't in Architects (${data.unmatched_architects.length})`}
              empty="No “Ar. …” references without an architect card."
              note="Tick the ones to add as Architects cards; their leads and walk-ins are linked straight after. Check the similar names first: if one is the same person, link the record to that card by hand instead.">
              {data.unmatched_architects.map((u) => (
                <label key={u.name} className="px-3 py-2 flex items-center gap-3 text-sm cursor-pointer hover:bg-[var(--surface-2)]">
                  <input type="checkbox" checked={!!pick[u.name]} onChange={(e) => setPick({ ...pick, [u.name]: e.target.checked })}
                    className="accent-[var(--brand)]" data-testid={`add-architect-${u.name}`} />
                  <UserPlus size={14} className="text-[var(--ink-3)]" />
                  <b>{u.name}</b>
                  <span className="text-xs text-[var(--ink-3)] truncate">{u.count} record(s): {u.references.join(", ")}</span>
                  {u.similar?.length ? (
                    <span className="text-xs text-amber-800" data-testid={`similar-${u.name}`}>similar: {u.similar.map((a) => a.name).join(", ")}</span>
                  ) : null}
                </label>
              ))}
            </Section>

            <Section title={`Leads without a customer card (${data.lead_gaps.length}${data.lead_gaps.length === 50 ? "+" : ""})`}
              empty="Every lead points at its customer card.">
              {data.lead_gaps.map((g) => (
                <Row key={g.id} left={<>{g.name} <span className="text-xs text-[var(--ink-3)]">{g.phone || "no phone"} · {fmtDate(g.date)}</span></>}
                  right={<Why g={g} />} />
              ))}
            </Section>

            <Section title={`Walk-ins whose customer card isn't linked (${data.visitor_gaps.length})`} empty="None."
              note={s.visitors.no_phone ? `${s.visitors.no_phone} walk-in(s) without a phone number are not listed: they can't be matched to a card by phone.` : undefined}>
              {data.visitor_gaps.map((g) => (
                <Row key={g.id} left={<>{g.name} <span className="text-xs text-[var(--ink-3)]">{g.phone || "no phone"}</span></>}
                  right={<Why g={g} />} />
              ))}
            </Section>

            <Section title={`Walk-ins that can't get a contact card (${(data.contact_gaps || []).length})`}
              empty="Every walk-in has, or can get, its contact card."
              note="Open the walk-in and add the missing name or number (or pick the architect); its card is made when you save.">
              {(data.contact_gaps || []).map((g) => (
                <Row key={g.id} left={<>{g.name || "(no name)"} <span className="text-xs text-[var(--ink-3)]">{g.phone || "no phone"} · {fmtDate(g.date)}</span></>}
                  right={<span className="text-[var(--ink-3)]" data-testid={`contact-gap-${g.id}`}>{g.why}</span>} />
              ))}
            </Section>

            <Section title={`Walk-ins to tie to a lead by hand (${(data.walk_in_lead_unsure || []).length})`}
              empty="Every walk-in on a lead's number is tied to it."
              note="The number is on several walk-ins or several leads, the lead is closed, or their divisions differ, so which goes with which is left to you: open the walk-in and Convert, which joins the open lead.">
              {(data.walk_in_lead_unsure || []).map((u) => (
                <Row key={u.phone} left={<><span className="font-mono">{u.phone}</span> <span className="text-xs text-[var(--ink-3)]">walk-ins: {u.walk_ins.map((w) => `${w.name} (${fmtDate(w.date)})`).join(", ")}</span></>}
                  right={<span data-testid={`walk-in-unsure-${u.phone}`}>leads: {u.leads.map((l) => `${l.name} (${fmtDate(l.date)})`).join(", ")}</span>} />
              ))}
            </Section>

            <Section title={`Same phone on several leads (${data.duplicate_leads.length})`} empty="No duplicate leads."
              note="Shown only: merge or close the extra leads by hand.">
              {data.duplicate_leads.map((d) => (
                <Row key={d.phone} left={<span className="font-mono">{d.phone}</span>}
                  right={d.leads.map((l) => `${l.name} (${fmtDate(l.date)})`).join(" · ")} />
              ))}
            </Section>
          </>
        )}
      </div>
    </>
  );
}

/** Phone numbers in standard form (docs/PHONE_NUMBERS.md "Fixing older numbers"): every customer, contact, architect,
 * lead and walk-in gets its country code (+91 unless the number says otherwise) and the number as bare digits, the
 * way every save now keeps it. Numbers that can't be read are listed for a person to fix on the record. Preview, run,
 * undo. */
/** Orders that Approve made by mistake: before Dec 13 2026, approving a quotation's discount also made a sales order.
 * Lists the orders with no Convert on record (and what hangs off each); ticked ones go back to open quotations through
 * Reopen quotation, which refuses any order with money, an invoice, a PO, a challan or a paid incentive.
 * docs/LEAD_TO_CASH.md "Orders made by Approve". */
function MistakenOrdersTool() {
  const [data, setData] = useState(null);
  const [ticked, setTicked] = useState({});
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const call = async (fn) => {
    setBusy(true);
    try { await fn(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't do that"); }
    finally { setBusy(false); }
  };
  const look = () => call(async () => { setData((await api.get("/admin/mistaken-orders", { skipCache: true })).data); setTicked({}); });
  const picked = Object.keys(ticked).filter((k) => ticked[k]);
  const reopen = () => call(async () => {
    if (!window.confirm(`Reopen ${picked.length} quotation${picked.length === 1 ? "" : "s"}? Their orders, projects and earned incentives go to the recycle bin and held stock is let go.`)) return;
    const { data: res } = await api.post("/admin/mistaken-orders/reopen", { quote_ids: picked }, { timeout: 300000 });
    setResult(res);
    toast.success(`${res.reopened} quotation${res.reopened === 1 ? "" : "s"} reopened`);
    setData((await api.get("/admin/mistaken-orders", { skipCache: true })).data);
    setTicked({});
  });
  const rows = data?.orders || [];
  const groups = rows.reduce((m, r) => { const k = r.division || "Other"; m[k] = [...(m[k] || []), r]; return m; }, {});
  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 text-sm space-y-2" data-testid="mistaken-orders-tool">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-heading font-semibold text-sm">Orders made by mistake</h2>
          <p className="text-xs text-[var(--ink-3)]">Until 13 Dec 2026, approving a quotation's discount also turned it into a sales order. These orders have no Convert to Sale on record. Tick the ones that aren't real sales to put their quotations back to Negotiation.</p>
        </div>
        {!data && <button type="button" className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="mistaken-orders-check">{busy ? "Checking…" : "Check"}</button>}
      </div>
      {result && (
        <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs text-emerald-900" data-testid="mistaken-orders-result">
          {result.reopened} reopened.{" "}
          {result.results.filter((r) => !r.ok).map((r) => `${r.quote_no || r.quote_id}: ${r.why}`).join(" · ")}
        </div>
      )}
      {data && (
        <>
          <p data-testid="mistaken-orders-summary">
            {data.count ? <><b>{data.count}</b> order{data.count === 1 ? "" : "s"} found, <b>{data.can_reopen}</b> with nothing after them (no money, invoice, PO, challan or paid incentive).</> : "No orders made by mistake were found."}
          </p>
          {Object.entries(groups).map(([div, list]) => (
            <div key={div} className="space-y-1">
              <h3 className="text-xs font-semibold text-[var(--ink-2)] mt-2">{div} · {list.length}</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="text-[var(--ink-3)] text-left">
                    <tr><th className="py-1 pr-2"></th><th className="pr-2">Quotation</th><th className="pr-2">Order</th><th className="pr-2">Customer</th>
                      <th className="pr-2 text-right">Value</th><th className="pr-2">Made</th><th className="pr-2">How sure</th><th>What hangs off it</th></tr>
                  </thead>
                  <tbody>
                    {list.map((r) => (
                      <tr key={r.sale_id} className="border-t border-[var(--border)]" data-testid={`mistaken-order-${r.sale_no}`}>
                        <td className="py-1 pr-2">
                          <input type="checkbox" disabled={!r.can_reopen || busy} checked={!!ticked[r.quote_id]}
                            onChange={(e) => setTicked((t) => ({ ...t, [r.quote_id]: e.target.checked }))} aria-label={`Reopen ${r.quote_no}`} />
                        </td>
                        <td className="pr-2"><a className="underline" href={`/quotes/${r.quote_id}`}>{r.quote_no || "—"}</a></td>
                        <td className="pr-2"><a className="underline" href={`/sales/${r.sale_id}`}>{r.sale_no}</a></td>
                        <td className="pr-2">{r.customer}</td>
                        <td className="pr-2 text-right">{inrFull(r.value)}</td>
                        <td className="pr-2 whitespace-nowrap">{fmtDate(r.date || r.created_at)}</td>
                        <td className="pr-2">{r.sure === "high" ? "Made by Approve" : "No Convert on record"}</td>
                        <td className={r.can_reopen ? "text-[var(--ink-3)]" : "text-[var(--danger)]"}>
                          {r.can_reopen ? "Nothing" : `${r.blockers.join(", ")}${r.paid ? ` (₹${Number(r.paid).toLocaleString("en-IN")} received)` : ""}`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-ghost text-sm" onClick={() => setTicked(Object.fromEntries(rows.filter((r) => r.can_reopen).map((r) => [r.quote_id, true])))} disabled={busy || !data.can_reopen}>Tick all that can be reopened</button>
            <button type="button" className="btn-primary text-sm disabled:opacity-50" onClick={reopen} disabled={busy || !picked.length} data-testid="mistaken-orders-reopen">{busy ? "Working…" : `Reopen ${picked.length || ""} ticked`}</button>
            <button type="button" className="btn-ghost text-sm" onClick={look} disabled={busy}>Check again</button>
            <button type="button" className="btn-ghost text-sm" onClick={() => { setData(null); setResult(null); }}>Close</button>
          </div>
        </>
      )}
    </section>
  );
}

function PhoneNumbersTool() {
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const call = async (fn) => {
    setBusy(true);
    try { await fn(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't do that"); }
    finally { setBusy(false); }
  };
  const look = () => call(async () => setPreview((await api.get("/admin/phone-numbers", { skipCache: true })).data));
  const apply = () => call(async () => {
    const { data } = await api.post("/admin/phone-numbers", {}, { timeout: 300000 });
    toast.success(`${data.fixed} phone number${data.fixed === 1 ? "" : "s"} put in standard form`);
    setPreview((await api.get("/admin/phone-numbers", { skipCache: true })).data);
  });
  const undo = () => call(async () => {
    const { data } = await api.post("/admin/phone-numbers/undo");
    toast.success(`Put back ${data.restored} phone number${data.restored === 1 ? "" : "s"}`);
    setPreview((await api.get("/admin/phone-numbers", { skipCache: true })).data);
  });
  const cols = Object.entries(preview?.collections || {});
  const review = cols.flatMap(([coll, c]) => c.review.map((r) => ({ ...r, coll, label: c.label })));
  const sample = cols.flatMap(([coll, c]) => c.fix.slice(0, 4).map((r) => ({ ...r, coll, label: c.label }))).slice(0, 12);
  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 text-sm space-y-2" data-testid="phone-numbers-tool">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-heading font-semibold text-sm">Phone numbers</h2>
          <p className="text-xs text-[var(--ink-3)]">Each number is kept as its country code plus the number (+91 98765 43210), so calls, WhatsApp and duplicate checks work the same everywhere. New saves do this already; this puts the older and imported numbers right.</p>
        </div>
        {!preview && <button type="button" className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="phone-numbers-preview">{busy ? "Checking…" : "Check"}</button>}
      </div>
      {preview && (
        <>
          <p data-testid="phone-numbers-summary">
            <b>{preview.fix}</b> number{preview.fix === 1 ? "" : "s"} to put in standard form, <b>{preview.ok}</b> already right
            {preview.review ? <>, <b>{preview.review}</b> that need a person (never changed here)</> : null}.
            {" "}{cols.filter(([, c]) => c.fix_count).map(([, c]) => `${c.label} ${c.fix_count}`).join(" · ")}
          </p>
          {sample.length > 0 && (
            <div className="rounded-lg border border-[var(--border)] divide-y divide-[var(--border)]" data-testid="phone-numbers-sample">
              {sample.map((r) => (
                <Row key={`${r.coll}-${r.id}`} left={<>{r.name || "(no name)"} <span className="text-xs text-[var(--ink-3)]">{r.label}</span></>}
                     right={<span className="font-mono">{String(r.before ?? "")} → {displayPhone(r.phone, r.phone_country_code)}</span>} />
              ))}
            </div>
          )}
          {review.length > 0 && (
            <Section title={`Numbers to fix by hand (${preview.review})`} empty=""
                     note="Open the record and correct the number: two numbers in one field go one in Phone, the other as a related contact.">
              {review.slice(0, 200).map((r) => (
                <Row key={`${r.coll}-${r.id}`} left={<>{r.name || "(no name)"} <span className="text-xs text-[var(--ink-3)]">{r.label}</span> <span className="font-mono">{r.phone}</span></>}
                     right={<span className="text-[var(--ink-3)]">{r.why}</span>} />
              ))}
            </Section>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-primary text-sm disabled:opacity-50" onClick={apply} disabled={busy || !preview.fix} data-testid="phone-numbers-apply">{busy ? "Working…" : "Fix phone numbers"}</button>
            {preview.last_run && <button type="button" className="btn-ghost text-sm" onClick={undo} disabled={busy} data-testid="phone-numbers-undo">Undo last run</button>}
            <button type="button" className="btn-ghost text-sm" onClick={() => setPreview(null)}>Close</button>
          </div>
        </>
      )}
    </section>
  );
}

/** Quotations saved without a lead (docs/QUOTE_LEADS.md): each joins its project's / order's / customer's lead, or a
 * lead is made per customer and division. New quotations get theirs on save; this ties up the older ones. Preview,
 * run, undo. */
function QuoteLeadsTool() {
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const call = async (fn) => {
    setBusy(true);
    try { await fn(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't do that"); }
    finally { setBusy(false); }
  };
  const look = () => call(async () => setPreview((await api.get("/admin/quote-leads", { skipCache: true })).data));
  const apply = () => call(async () => {
    const { data } = await api.post("/admin/quote-leads", {}, { timeout: 300000 });
    toast.success(`${data.quotes} quotation${data.quotes === 1 ? "" : "s"} put on a lead, ${data.made} lead${data.made === 1 ? "" : "s"} made`);
    setPreview((await api.get("/admin/quote-leads", { skipCache: true })).data);
  });
  const undo = () => call(async () => {
    const { data } = await api.post("/admin/quote-leads/undo");
    toast.success(`Took back ${data.restored} quotation${data.restored === 1 ? "" : "s"}, removed ${data.removed} lead${data.removed === 1 ? "" : "s"}`);
    setPreview((await api.get("/admin/quote-leads", { skipCache: true })).data);
  });
  const o = preview?.by_outcome || {};
  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 text-sm space-y-2" data-testid="quote-leads-tool">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-heading font-semibold text-sm">Quotations with no lead</h2>
          <p className="text-xs text-[var(--ink-3)]">Every quotation now sits on a lead (the enquiry), as a Salesforce quote sits on its opportunity. New ones get it when saved; this ties up the ones saved before.</p>
        </div>
        {!preview && <button type="button" className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="quote-leads-preview">{busy ? "Checking…" : "Check"}</button>}
      </div>
      {preview && (
        <>
          <p data-testid="quote-leads-summary">
            {preview.quotes ? <><b>{preview.quotes}</b> quotation{preview.quotes === 1 ? "" : "s"} with no lead: <b>{preview.join_existing}</b> join
              the lead they belong to (their project's, order's or customer's), <b>{preview.new_quotes}</b> get <b>{preview.new_leads}</b> new
              lead{preview.new_leads === 1 ? "" : "s"}, one per customer and division ({o.open || 0} open at Quoted, {o.won || 0} won, {o.lost || 0} lost).
              Orders and projects made from them get the lead too.</> : "Every quotation is on a lead."}
          </p>
          {preview.new?.length > 0 && (
            <p className="text-xs text-[var(--ink-3)]">
              New leads: {preview.new.slice(0, 12).map((n) => `${n.name || "(no name)"}${n.division ? ` · ${n.division}` : ""}${n.quotes > 1 ? ` (${n.quotes} quotations)` : ""}`).join("; ")}{preview.new.length > 12 ? "…" : ""}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-primary text-sm disabled:opacity-50" onClick={apply} disabled={busy || !preview.quotes} data-testid="quote-leads-apply">{busy ? "Working…" : "Put them on leads"}</button>
            {preview.last_run && <button type="button" className="btn-ghost text-sm" onClick={undo} disabled={busy} data-testid="quote-leads-undo">Undo last run ({preview.last_run.count})</button>}
            <button type="button" className="btn-ghost text-sm" onClick={() => setPreview(null)}>Close</button>
          </div>
        </>
      )}
    </section>
  );
}

/** Receipts saved on Payments & Tax Invoices before they reached the customer-receipt ledger: until they are added,
 * order balances, invoices, reminders and P&L don't count them. One that looks already recorded through Record payment
 * starts unticked, so it isn't counted twice. docs/DATA_MODEL_FIXES.md "One ledger for customer money". */
function SplitReceiptsTool() {
  const [preview, setPreview] = useState(null);
  const [ticked, setTicked] = useState({});
  const [lastAdded, setLastAdded] = useState([]);
  const [busy, setBusy] = useState(false);
  const call = async (fn) => {
    setBusy(true);
    try { await fn(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't do that"); }
    finally { setBusy(false); }
  };
  const fetchRows = async () => {
    const { data } = await api.get("/admin/finance-payments/ledger", { skipCache: true });
    setPreview(data);
    setTicked(Object.fromEntries((data.rows || []).map((r) => [r.id, !r.may_be_recorded])));
  };
  const look = () => call(fetchRows);
  const ids = Object.keys(ticked).filter((k) => ticked[k]);
  const apply = () => call(async () => {
    const { data } = await api.post("/admin/finance-payments/ledger", { ids }, { timeout: 300000 });
    const added = (data.added || []).map((a) => a.id);
    setLastAdded(added);
    toast.success(`${added.length} receipt${added.length === 1 ? "" : "s"} added to the ledger`);
    await fetchRows();
  });
  const undo = () => call(async () => {
    const { data } = await api.post("/admin/finance-payments/ledger/undo", { ids: lastAdded });
    toast.success(`Took out ${data.removed} ledger row${data.removed === 1 ? "" : "s"}`);
    setLastAdded([]);
    await fetchRows();
  });
  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 text-sm space-y-2" data-testid="split-receipts-tool">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-heading font-semibold text-sm">Receipts from Payments &amp; Tax Invoices</h2>
          <p className="text-xs text-[var(--ink-3)]">Money recorded there now goes into the same receipt ledger as Record payment, so order balances, invoices and P&amp;L count it. This adds the ones saved before.</p>
        </div>
        {!preview && <button type="button" className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="split-receipts-preview">{busy ? "Checking…" : "Check"}</button>}
      </div>
      {preview && (
        <>
          <p data-testid="split-receipts-summary">
            {preview.count ? <><b>{preview.count}</b> receipt{preview.count === 1 ? "" : "s"} ({inrFull(preview.total)}) not in the ledger yet.
              Ones marked "may already be recorded" match a Record-payment entry on the same order within a week: leave them unticked unless you're sure.</>
              : "Every receipt is in the ledger."}
          </p>
          {preview.rows?.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead><tr className="text-left text-[var(--ink-3)]"><th className="py-1 pr-2">Add</th><th className="pr-2">Date</th><th className="pr-2">Order</th><th className="pr-2 text-right">Bank</th><th className="pr-2 text-right">Other</th><th className="text-right">Total</th></tr></thead>
                <tbody>
                  {preview.rows.map((r) => (
                    <tr key={r.id} className="border-t border-[var(--border)]">
                      <td className="py-1 pr-2"><input type="checkbox" aria-label={`Add receipt of ${r.date}`} checked={!!ticked[r.id]}
                        onChange={(e) => setTicked((t) => ({ ...t, [r.id]: e.target.checked }))} data-testid={`split-receipt-${r.id}`} /></td>
                      <td className="pr-2 whitespace-nowrap">{fmtDate(r.date)}</td>
                      <td className="pr-2">{r.sale_no || (r.project_id ? "Project, no order" : "Not linked")}
                        {r.may_be_recorded && <span className="ml-1 text-amber-800">· may already be recorded</span>}</td>
                      <td className="pr-2 text-right whitespace-nowrap">{inrFull(r.bank)}</td>
                      <td className="pr-2 text-right whitespace-nowrap">{inrFull(r.other)}</td>
                      <td className="text-right whitespace-nowrap">{inrFull(r.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-primary text-sm disabled:opacity-50" onClick={apply} disabled={busy || !ids.length} data-testid="split-receipts-apply">{busy ? "Working…" : `Add ${ids.length} to the ledger`}</button>
            {lastAdded.length > 0 && <button type="button" className="btn-ghost text-sm" onClick={undo} disabled={busy} data-testid="split-receipts-undo">Undo ({lastAdded.length})</button>}
            <button type="button" className="btn-ghost text-sm" onClick={() => setPreview(null)}>Close</button>
          </div>
        </>
      )}
    </section>
  );
}

// Record page for a duplicate's ids, where the object has one (Salesforce: the duplicate list links to each record).
const RECORD_PAGES = { leads: "/leads/", quotes: "/quotes/", sales: "/sales/", projects: "/projects/",
  manufacturer_orders: "/manufacturer-orders/", inventory: "/inventory/" };
const OBJECT_NAMES = { inventory: "Stock items", leads: "Leads", sales: "Sales orders", invoices: "Invoices", payments: "Payments", quotes: "Quotations",
  purchase_orders: "Purchase orders", fulfilment_outbox: "Vendor PO events", credit_notes: "Credit notes", projects: "Projects",
  manufacturer_orders: "Vendor orders", delivery_challans: "Delivery challans", service_tickets: "Service tickets" };

/** Uniqueness rules (GET /admin/integrity): which ones the database enforces, and the records holding the others back.
 *  "Check again" (POST /admin/integrity/check) builds the rules whose duplicates were cleared. Read-only otherwise. */
function IntegrityTool() {
  const [rules, setRules] = useState(null);
  const [busy, setBusy] = useState(false);
  const call = async (fn) => {
    setBusy(true);
    try { await fn(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't check"); }
    finally { setBusy(false); }
  };
  const look = () => call(async () => {
    const { data } = await api.get("/admin/integrity", { skipCache: true });
    setRules(data.rules || []);
  });
  const recheck = () => call(async () => {
    const { data } = await api.post("/admin/integrity/check", {}, { timeout: 300000 });
    setRules(data.rules || []);
    const off = (data.rules || []).filter((r) => !r.enforced).length;
    toast.success(off ? `${off} rule${off === 1 ? "" : "s"} still waiting` : "Every rule is switched on");
  });
  const waiting = (rules || []).filter((r) => !r.enforced);
  const showValue = (v) => (v && typeof v === "object" ? Object.values(v).filter(Boolean).join(" · ") : String(v ?? ""));
  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 text-sm space-y-2" data-testid="integrity-tool">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-heading font-semibold text-sm">Integrity check</h2>
          <p className="text-xs text-[var(--ink-3)]">Rules that stop the same thing being saved twice: one lead per walk-in, one order per quotation, each invoice or order number used once. A rule switches on only when no old duplicates are in the way.</p>
        </div>
        <div className="flex gap-2">
          {!rules && <button type="button" className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="integrity-look">{busy ? "Checking…" : "Check"}</button>}
          {rules && <button type="button" className="btn-ghost text-sm" onClick={recheck} disabled={busy} data-testid="integrity-recheck">{busy ? "Checking…" : "Check again"}</button>}
        </div>
      </div>
      {rules && (
        <>
          <p data-testid="integrity-summary">
            {waiting.length ? <><b>{rules.length - waiting.length}</b> of {rules.length} rules are on. Fix or remove the duplicates below (change a number, or delete the extra record), then press Check again.</>
              : <>All {rules.length} rules are on. Nothing to do.</>}
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead><tr className="text-left text-[var(--ink-3)]"><th className="py-1 pr-2">Rule</th><th className="pr-2">Object</th><th className="pr-2">Status</th><th>Duplicates</th></tr></thead>
              <tbody>
                {rules.map((r) => (
                  <tr key={`${r.collection}.${r.field}`} className="border-t border-[var(--border)] align-top" data-testid={`integrity-${r.collection}-${r.field}`}>
                    <td className="py-1 pr-2">{r.rule}</td>
                    <td className="pr-2 whitespace-nowrap">{OBJECT_NAMES[r.collection] || r.collection}</td>
                    <td className="pr-2 whitespace-nowrap">{r.enforced
                      ? <span className="tone-pill--won px-1.5 py-0.5 rounded">On</span>
                      : <span className="tone-pill--closing px-1.5 py-0.5 rounded">Waiting</span>}</td>
                    <td>
                      {!r.duplicates?.length ? <span className="text-[var(--ink-3)]">None</span> : (
                        <ul className="space-y-1">
                          {r.duplicates.map((d, i) => (
                            <li key={i}>
                              <b>{showValue(d.value)}</b> on {d.count} records
                              {RECORD_PAGES[r.collection] && <>: {d.ids.map((id, j) => (
                                <a key={id} href={`${RECORD_PAGES[r.collection]}${id}`} target="_blank" rel="noreferrer" className="text-[var(--accent)] underline mr-1">record {j + 1}</a>))}</>}
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button type="button" className="btn-ghost text-sm" onClick={() => setRules(null)}>Close</button>
        </>
      )}
    </section>
  );
}

const VALIDATOR_NAMES = { ...OBJECT_NAMES, customers: "Customers", warranties: "Warranties", opportunities: "Opportunities",
  payment_allocations: "Payment allocations", assets: "Installed assets", site_visits: "Site visits" };
const FIELD_RULE = { id: "required", text: "required (blank allowed)", "id?": "text when filled", "text?": "text when filled" };

/** Shape rules (GET /admin/validators): the database refuses a record that loses its company, division or parent link.
 *  A rule waits while stored records would fail it; this company's ones are listed to fix, then Check again. */
function ValidatorsTool() {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const call = async (fn) => {
    setBusy(true);
    try { await fn(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't check"); }
    finally { setBusy(false); }
  };
  const look = () => call(async () => setData((await api.get("/admin/validators", { skipCache: true })).data));
  const recheck = () => call(async () => {
    const { data: res } = await api.post("/admin/validators/check", {}, { timeout: 300000 });
    setData(res);
    const off = (res.collections || []).filter((c) => c.state !== "applied").length;
    toast.success(off ? `${off} still waiting` : "Every shape rule is on");
  });
  const rows = data?.collections || [];
  const on = rows.filter((c) => c.state === "applied").length;
  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 text-sm space-y-2" data-testid="validators-tool">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-heading font-semibold text-sm">Record shape rules</h2>
          <p className="text-xs text-[var(--ink-3)]">The database refuses a record saved without its company, its division or the record it belongs to (an opportunity without its lead, an asset without its project). A rule switches on only when no stored record would break it.</p>
        </div>
        {!data && <button type="button" className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="validators-look">{busy ? "Checking…" : "Check"}</button>}
        {data && <button type="button" className="btn-ghost text-sm" onClick={recheck} disabled={busy} data-testid="validators-recheck">{busy ? "Checking…" : "Check again"}</button>}
      </div>
      {data && (
        <>
          <p data-testid="validators-summary">
            {on === rows.length ? <>All {rows.length} rules are on.</>
              : <><b>{on}</b> of {rows.length} rules are on. Fix the records listed below, then press Check again.</>}
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead><tr className="text-left text-[var(--ink-3)]"><th className="py-1 pr-2">Object</th><th className="pr-2">Fields</th><th className="pr-2">Status</th><th>Records to fix</th></tr></thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.collection} className="border-t border-[var(--border)] align-top" data-testid={`validator-${c.collection}`}>
                    <td className="py-1 pr-2 whitespace-nowrap">{VALIDATOR_NAMES[c.collection] || c.collection}</td>
                    <td className="pr-2">{Object.entries(c.rules || {}).map(([f, k]) => `${f}: ${FIELD_RULE[k] || k}`).join(" · ")}</td>
                    <td className="pr-2 whitespace-nowrap">{c.state === "applied"
                      ? <span className="tone-pill--won px-1.5 py-0.5 rounded">On</span>
                      : <span className="tone-pill--closing px-1.5 py-0.5 rounded" title={c.reason}>{c.state === "skipped" ? "Waiting" : c.state === "error" ? "Not available" : "Not checked"}</span>}</td>
                    <td>
                      {!c.failing_here ? <span className="text-[var(--ink-3)]">None</span> : (
                        <ul className="space-y-1">
                          <li>{c.failing_here} record{c.failing_here === 1 ? "" : "s"}{c.failing_here > c.examples.length ? `, first ${c.examples.length}` : ""}:</li>
                          {c.examples.map((e) => (
                            <li key={e.id || e.problems.join()}>
                              {RECORD_PAGES[c.collection] && e.id
                                ? <a href={`${RECORD_PAGES[c.collection]}${e.id}`} target="_blank" rel="noreferrer" className="text-[var(--accent)] underline">{e.id}</a>
                                : <b>{e.id || "no id"}</b>}: {e.problems.join(", ")}
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button type="button" className="btn-ghost text-sm" onClick={() => setData(null)}>Close</button>
        </>
      )}
    </section>
  );
}

/** Vendor orders kept in purchase orders (GET|POST /admin/vendor-orders/merge): this company's vendor orders before and
 *  after the move, side by side, and a button that copies any still missing (start-up already does this). */
function VendorOrderMergeTool() {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const call = async (fn) => {
    setBusy(true);
    try { await fn(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't check"); }
    finally { setBusy(false); }
  };
  const look = () => call(async () => setData((await api.get("/admin/vendor-orders/merge", { skipCache: true })).data));
  const run = () => call(async () => {
    const { data: res } = await api.post("/admin/vendor-orders/merge", {}, { timeout: 300000 });
    setData({ plan: { to_copy: 0, to_refresh: 0, already_copied: res.check.merged, changed_in_both: res.result.changed_in_both,
      id_clashes: res.result.id_clashes }, check: res.check });
    toast.success(`${res.result.copied} copied, ${res.result.refreshed} brought up to date`);
  });
  const c = data?.check;
  const same = c && c.missing_from_merged.length === 0 && c.vendor_order_cost_originals === c.vendor_order_cost_merged;
  const waiting = data ? data.plan.to_copy + data.plan.to_refresh : 0;
  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 text-sm space-y-2" data-testid="vo-merge-tool">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-heading font-semibold text-sm">Vendor orders kept with purchase orders</h2>
          <p className="text-xs text-[var(--ink-3)]">Vendor orders are now stored with purchase orders. This compares your vendor orders before and after the move: how many, and their cost before GST.</p>
        </div>
        {!data && <button type="button" className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="vo-merge-look">{busy ? "Checking…" : "Check"}</button>}
      </div>
      {c && (
        <>
          <p data-testid="vo-merge-summary">
            {same ? <>All {c.originals} vendor orders are in place, cost {inrFull(c.vendor_order_cost_merged)} both before and after.</>
              : <>Before: <b>{c.originals}</b> orders, {inrFull(c.vendor_order_cost_originals)}. After: <b>{c.merged}</b> orders, {inrFull(c.vendor_order_cost_merged)}.</>}
            {c.only_in_merged > 0 && <> {c.only_in_merged} made since the move.</>}
          </p>
          {c.missing_from_merged.length > 0 && <p className="text-xs" data-testid="vo-merge-missing">Not moved yet: {c.missing_from_merged.join(", ")}</p>}
          {(data.plan.id_clashes || []).length > 0 && <p className="text-xs" data-testid="vo-merge-clashes">Held back (a purchase order already uses the id): {data.plan.id_clashes.join(", ")}</p>}
          {(data.plan.changed_in_both || []).length > 0 && <p className="text-xs">Changed in both places, the newer copy kept: {data.plan.changed_in_both.join(", ")}</p>}
          <div className="flex gap-2">
            {waiting > 0 && <button type="button" className="btn-primary text-sm" onClick={run} disabled={busy} data-testid="vo-merge-run">{busy ? "Working…" : `Move ${waiting} now`}</button>}
            <button type="button" className="btn-ghost text-sm" onClick={() => setData(null)}>Close</button>
          </div>
        </>
      )}
    </section>
  );
}

/** Why a record has no customer card, and the cards it may belong to (by phone only, never by name) for a person to check. */
function Why({ g }) {
  return (
    <span className="text-[var(--ink-3)]" data-testid={`gap-${g.id}`}>
      {g.why}
      {g.candidates?.length ? <> · possible: {g.candidates.map((c) => `${c.name} (${c.why})`).join(", ")}</> : null}
    </span>
  );
}

function Stat({ label, value, sub }) {
  return (
    <div className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4">
      <div className="text-xs text-[var(--ink-3)]">{label}</div>
      <div className="text-2xl font-semibold mt-1">{value}</div>
      <div className="text-xs text-[var(--ink-3)] mt-1">{sub}</div>
    </div>
  );
}

function Section({ title, empty, note, children }) {
  const items = Array.isArray(children) ? children.filter(Boolean) : children ? [children] : [];
  return (
    <section>
      <h2 className="font-heading font-semibold text-sm mb-1">{title}</h2>
      {note && <p className="text-xs text-[var(--ink-3)] mb-2">{note}</p>}
      <div className="bg-[var(--surface)] border border-[var(--border)] rounded-xl divide-y divide-[var(--border)] max-h-80 overflow-y-auto">
        {items.length ? items : <div className="px-3 py-3 text-sm text-[var(--ink-3)]">{empty}</div>}
      </div>
    </section>
  );
}

function Row({ left, right }) {
  return (
    <div className="px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-sm">
      <span className="truncate">{left}</span><span className="text-xs">{right}</span>
    </div>
  );
}
