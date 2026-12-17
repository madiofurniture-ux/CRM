# Global search (Ctrl K / ⌘ K)

One box in the header finds pages and records. Typing two letters shows matching pages at once; records follow
from `GET /api/search?q=` a moment later.

## What it finds

| Kind | Found by | Opens |
| --- | --- | --- |
| Customer | name, phone, alt phone, email, code, company | the customer's page |
| Lead | name, phone, WhatsApp, reference, email | the lead |
| Quotation | quote no., customer, phone | the quotation |
| Sales order | order no., customer, phone | the order (`/sales/:id`) |
| Tax invoice | invoice no., customer | Tax Invoices, searched for that number |
| Purchase order | PO no., vendor code (supplier name only with "See supplier names") | Purchase Orders, searched for that PO |
| E-way bill | EWB no., invoice or challan no. | E-way bills, "All" tab, searched for that bill |
| Project, service ticket, architect, walk-in, contact | their numbers, names and phones | the record or its list |
| Stock item | SKU, vendor code, name | the item's own page (`/inventory/:id`) |
| Catalogue product, staff | code / name | the catalogue / roles |

## Rules

- Each kind is searched only when the person's Role may open that screen, and only within their own / team / all
  scope, so the box never shows what the screen would refuse. An e-way bill shows only when its invoice or challan
  is one the person may open.
- No amounts on orders, invoices, purchase orders or e-way bills. An order or bill total can carry the cash part,
  and a PO total is the landing cost; both stay with admin and the promoters (the landing-price and cash rule).
- A supplier's name on a PO, and searching by it, needs "See supplier names"; everyone else sees the vendor code.

## Salesforce and Dynamics

Salesforce's global search and Dynamics 365's relevance search both cover orders, invoices and purchase documents
by number and respect the person's record access (sharing rules / security roles). We borrowed that: one box for
every document number, filtered by the same scope as the screen. We kept our own rule that money totals and supplier
names never show in a result line, where both products would show the record's name fields freely.
