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
