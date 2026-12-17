# Home overview

The top of Home, built from the MADIO CRM redesign page (owner, Dec 17 2026). Data comes from
`GET /api/home/overview?division=` (backend/home_overview.py), `/followups/summary`, today's site visits,
`/approvals/count` and `/inventory/low-stock`.

## What it shows

1. **This month, visitor to payment**: walk-ins, leads, quotations, sales orders, delivered, fully paid, counted
   from the 1st of the month, with the biggest drop named. A step the person can't see (for example visitors for a
   rep without the visitors module) is left out, not shown as zero.
2. **Money**, each card only for people allowed to see it:
   - Booked this month, against the same days last month (sales view, own scope for reps).
   - Customers owe, with the part on orders over 30 days old (receipt modules, company-wide only).
   - We owe vendors (billed purchases less payments, plus what is on order). This is purchase cost, so it needs
     landing-price access (`view_cost`) and company-wide cash book access; it is hidden when a division is picked.
     The cash part follows the cash-part lock in `creditors_ageing`.
   - Architect commissions payable now and pending (commissions view).
3. **Worth your attention** (rules, no paid AI):
   - E-way bill: generated bills whose goods are not delivered and whose validity ends within 8 hours or has
     ended, nearest first, with "Extend on the portal" while the portal's extension window is open. Only bills
     whose invoice or challan the person may open; bill and document numbers only, never amounts. (Dynamics shows
     expiring documents as a role-centre cue; Salesforce as a list-view alert. We borrowed the cue on Home.)
   - Going cold: quotes of Rs 10 lakh or more with no call in 7 days.
   - Delivery risk: vendor orders still Quoted, Confirmed or In Production within 10 days of the promised date
     (order code and vendor code only, never amounts).
   - Ready to close: shared quotes the customer opened 3 or more times this week (opens are now logged on the
     public quote link, last 50 kept).
   - Approvals waiting and items out of or low on stock (kept from the old Today panel).
4. **My day**: calls due (late first), today's site visits for the person, and payments to collect, with filter
   chips and a call button on phones.

Division chips (All, Furniture, Madio Architectural Plasters, Doors and Windows) filter the funnel, money and cards.

## Salesforce and Dynamics

- Salesforce Lightning Home: Today panel, assistant and Einstein insight cards. The useful cards need paid
  Einstein add-ons.
- Dynamics 365 Sales: sales accelerator work list ("my day"), assistant cards built from rules, funnel chart on the
  sales dashboard.
- Borrowed: the Dynamics work list and rule cards (free to run), the funnel with the biggest drop called out.
  Payables shown beside receivables is MADIO's own, for the promoters.

## Linked counts (Dec 18 2026)

The owner saw 31 walk-ins, 20 leads and 26 quotations for the month and expected every quotation to have a lead
behind it. Each step used to count only records dated this month, so a quotation for a November lead (or one made
without any lead, from Store walk, Quote Builder or a customer) made "Quotations" bigger than "Leads".

Now a step also counts the earlier records behind this month's later steps: a quotation brings its lead (by lead id,
then the same customer, then the same phone), and that lead its walk-in. "N from before this month" shows under
Leads, and "N quotations this month have no lead behind them" shows in red, so the gap is visible instead of making
the numbers look wrong. The earlier records are looked up under the caller's own access, as every other step.

Salesforce and Dynamics both draw a funnel over one record type (opportunities by stage). We kept MADIO's whole chain
but borrowed their cohort idea: a record is counted at every stage it has passed through.
