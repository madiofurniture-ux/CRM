import { useEffect, useState } from "react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

// WhatsApp reports (docs/WHATSAPP.md "Chat menus, links and reports"): new chats, how fast each person first replies,
// where chats came from, and broadcast results, over the last 7, 30 or 90 days. Needs WhatsApp Inbox for the whole
// company (GET /whatsapp/reports says why when it refuses).

const err = (e, fallback) => formatApiError(e?.response?.data?.detail) || fallback;

function mins(m) {
  if (m == null) return "—";
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return h < 24 ? `${h} h ${m % 60} min` : `${Math.round(h / 24)} days`;
}

function Tile({ k, v, sub }) {
  return (
    <div className="rounded border border-[var(--color-border)] px-3 py-2">
      <div className="text-[11px] text-[var(--color-text-muted)]">{k}</div>
      <div className="text-lg font-semibold tabular-nums">{v}</div>
      {sub && <div className="text-[11px] text-[var(--color-text-muted)]">{sub}</div>}
    </div>
  );
}

function Table({ head, rows, empty }) {
  if (!rows.length) return <p className="text-sm text-[var(--color-text-muted)]">{empty}</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead><tr className="text-left text-xs text-[var(--color-text-muted)]">{head.map((h, i) => <th key={h} className={`py-1 pr-3 font-semibold ${i ? "text-right" : ""}`}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-[var(--color-border)]">{r.map((c, j) => <td key={j} className={`py-1.5 pr-3 ${j ? "text-right tabular-nums" : ""}`}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export default function WhatsAppReports() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setData(null); setError("");
    api.get("/whatsapp/reports", { params: { days }, skipCache: true })
      .then(({ data: d }) => setData(d))
      .catch((e) => { const m = err(e, "Could not load the reports"); setError(m); if (e?.response?.status !== 403) toast.error(m); });
  }, [days]);
  const peak = Math.max(1, ...(data?.per_day || []).map((d) => d.new_chats));
  const s = data?.summary;
  const b = data?.broadcasts?.totals;
  return (
    <div className="space-y-5 max-w-5xl" data-testid="wa-reports">
      <div className="flex items-center gap-2 text-sm">
        <span className="text-[var(--color-text-muted)]">Last</span>
        {[7, 30, 90].map((d) => (
          <button key={d} type="button" onClick={() => setDays(d)}
                  className={`px-2.5 py-1 rounded-full border text-xs ${days === d ? "bg-[var(--color-primary)] text-white border-transparent" : "border-[var(--color-border)]"}`}>{d} days</button>
        ))}
      </div>
      {error && <p className="text-sm text-[var(--color-danger)]">{error}</p>}
      {!data && !error && <p className="text-sm">Loading…</p>}
      {data && (
        <>
          {data.partial && (
            <p className="rounded border border-amber-300 bg-amber-50 text-amber-800 text-sm px-3 py-2">
              There are too many chats in this period to count them all, so these figures cover only part of it. Pick a shorter period.
            </p>
          )}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <Tile k="New chats" v={s.new_chats} sub={`${s.unanswered_chats} not answered yet`} />
            <Tile k="Typical first reply" v={mins(s.median_first_reply_mins)} sub="half of chats got a reply sooner" />
            <Tile k="Messages received" v={s.received} />
            <Tile k="Messages sent" v={s.sent} sub={`${s.auto_sent} sent automatically`} />
          </div>
          <section>
            <h3 className="text-sm font-semibold mb-2">New chats each day</h3>
            <div className="flex items-end gap-[2px] h-24" role="img" aria-label="New chats each day">
              {data.per_day.map((d) => (
                <div key={d.date} title={`${d.date}: ${d.new_chats} new chats, ${d.received} messages in, ${d.sent} out`}
                     className="flex-1 bg-[var(--color-primary)] opacity-80 rounded-t-sm min-h-[2px]"
                     style={{ height: `${Math.max(2, (d.new_chats / peak) * 100)}%` }} />
              ))}
            </div>
          </section>
          <section>
            <h3 className="text-sm font-semibold mb-2">Team</h3>
            <Table head={["Person", "Chats given", "First replies", "Typical first reply", "Messages sent"]}
                   rows={data.staff.map((p) => [p.name, p.chats, p.first_replies, mins(p.median_first_reply_mins), p.sent])}
                   empty="No replies from the team in this period." />
          </section>
          <section>
            <h3 className="text-sm font-semibold mb-2">Where chats came from</h3>
            <Table head={["Source", "Chats", "Became leads"]} rows={data.sources.map((r) => [r.source, r.chats, r.leads])}
                   empty="No new chats in this period." />
          </section>
          <section>
            <h3 className="text-sm font-semibold mb-2">Broadcasts</h3>
            {b.broadcasts > 0 && (
              <p className="text-xs text-[var(--color-text-muted)] mb-2">
                {b.broadcasts} broadcasts, {b.sent} sent: {b.delivered_pct}% delivered, {b.read_pct}% read, {b.replied_pct}% replied.
              </p>
            )}
            <Table head={["Broadcast", "Sent", "Delivered", "Read", "Replied", "Failed"]}
                   rows={data.broadcasts.rows.map((r) => [r.name, r.sent, r.delivered, r.read, r.replied, r.failed])}
                   empty="No broadcasts in this period." />
          </section>
        </>
      )}
    </div>
  );
}
