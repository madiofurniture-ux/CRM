# End-to-end data model

How one customer enquiry becomes cash, a finished site and a warranty, across Madio Furniture, Madio Doors & Windows
(D&W) and Madio Architectural Plasters (MAP). Source: the December 2026 go-live data model audit (score 62/100) and
`docs/DATA_MODEL_FIXES.md` (fixes 1–10, all built). Every collection carries `tenant_id` and `division`; reads go
through `tenancy.scope`, writes through `tenancy.stamp`.

## The record chain (built)

```
Visitor ─▶ Lead (one per enquiry; divisions[]) ─▶ Quotation (versions; one primary per lead+division)
   │            │                                      │ quote_lines (opening_id for D&W)
   │            └─ D&W Survey ─▶ Openings ──────────────┘
   ▼
Customer (customer_id on every child; delete refused while children exist)
   └─▶ Sales Order (won quote) ─▶ order lines (opening_id) ─▶ Purchase Order / Vendor Order (counted once) ─▶ Challan
          ├─▶ Tax Invoice ─▶ Payments (one receipt ledger)  ─▶ Credit Note
          └─▶ Project (milestones) ─▶ Completion ─▶ Warranty (one per project) ─▶ Service Tickets (warranty_id)
```

| Link | Cardinality | Key | Status |
|---|---|---|---|
| Customer → Leads / Quotes / Orders / Projects / Invoices / Payments | 1 : many | `customer_id` | built, indexed, delete-guarded |
| Lead → Quotations | 1 : many, one primary per division | `lead_id`, `primary_lead_id`+`primary_division` | built (fix 5) |
| Lead → Opportunities → Quotations | 1 : one per division : many | `opportunities.lead_id`+`division_key`, `quotes.opportunity_id` | built (next phase 1) |
| D&W Survey → Quotation | 1 : 1 | `dw_surveys.quote_id`, `quotes.survey_id` | built (fix 7) |
| Opening → Quote line → Order line → PO line | 1 : 1 chain | `opening_id` | built (fix 7) |
| Quotation (won) → Sales Order | 1 : 1 | `quote_id` | built |
| Sales Order → Project | 1 : 1 | `sale_id` / `project_id` | built |
| Order → Invoices → Payments | 1 : many | `sale_id`, `against_sale_id` | built (fix 1, one ledger) |
| PO ↔ Vendor Order | 1 : 1, cost counted once | `po_id` / `manufacturer_order_id` | built (fix 2) |
| Project → Warranty | 1 : 1 | `warranties.project_id` (unique) | built (fix 9) |
| Warranty → Service Tickets | 1 : many | `warranty_id` | built (fix 9) |
| Owner name → User | many : 1 | `*_id` beside owner names | built (fix 4) |

## Target ERD

```mermaid
erDiagram
    CUSTOMER ||--o{ CONTACT : has
    CUSTOMER ||--o{ LEAD : raises
    LEAD ||--o{ OPPORTUNITY : "one per division"
    OPPORTUNITY ||--o{ QUOTATION : versions
    LEAD ||--o{ QUOTATION : "primary per division (kept one release)"
    DW_SURVEY ||--o{ OPENING : measures
    DW_SURVEY ||--o| QUOTATION : "quoted once"
    OPENING ||--o| QUOTE_LINE : priced
    QUOTATION ||--o{ QUOTE_LINE : contains
    QUOTATION ||--o| SALES_ORDER : won
    SALES_ORDER ||--o{ ORDER_LINE : contains
    ORDER_LINE ||--o{ PO_LINE : sourced
    SALES_ORDER ||--o{ INVOICE : billed
    INVOICE ||--o{ PAYMENT_ALLOCATION : "paid by"
    PAYMENT ||--o{ PAYMENT_ALLOCATION : "split over"
    SALES_ORDER ||--o| PROJECT : executes
    PROJECT ||--o{ SITE_VISIT : "work orders"
    SERVICE_TICKET ||--o{ SITE_VISIT : "service visit"
    SITE_VISIT ||--o{ DW_SURVEY : "survey visit"
    SITE_VISIT ||--o{ MEASUREMENT : measures
    PROJECT ||--o{ FINISH_SELECTION : "Madio Architectural Plasters finish"
    FINISH_SELECTION ||--o{ QUOTE_LINE : "approved finish"
    FINISH_SELECTION ||--o{ ORDER_LINE : "approved finish"
    PROJECT ||--o| WARRANTY : "on completion"
    PROJECT ||--o{ ASSET : installed
    ORDER_LINE ||--o{ ASSET : "one per unit"
    WARRANTY ||--o{ ASSET : covers
    WARRANTY ||--o{ SERVICE_TICKET : covers
    ASSET ||--o{ SERVICE_TICKET : "about"
```

## Future phase (all eight items built)

1. ~~**Opportunity per division**~~ — **built**: `opportunities`, one per (lead, division), owning stage, value, owner
   and close date; quotations carry `opportunity_id`; pipelines read it (`docs/DATA_MODEL_FIXES.md` "Opportunities").
2. ~~**Payment allocation**~~ — **built**: `payment_allocations` (payment, invoice, order, amount); one receipt settles
   many invoices and one invoice takes many receipts; outstanding = total − credit notes − allocated
   (`docs/DATA_MODEL_FIXES.md` "Payment allocations").
3. ~~**Asset**~~ — **built**: `assets`, one per installed order-line unit (window, piece, Madio Architectural Plasters
   area), written on Installation / Application; tickets carry `asset_id` (`docs/DATA_MODEL_FIXES.md` "Assets").
4. ~~**Site visit / work order**~~ — **built**: `site_visits` (survey / measurement / install / application / snag /
   service, crew, check-in / out, photos) with `measurements`; surveys carry `visit_id`; Madio Architectural Plasters
   applicator jobs are "application" visits (`docs/DATA_MODEL_FIXES.md` "Site visits").
5. ~~**Finish selection for MAP**~~ — **built**: `finish_selections` (shade, texture, sheen, area; Proposed → Approved /
   Rejected); Sample Approval and the order need an approved finish; lines carry `finish_selection_id`
   (`docs/DATA_MODEL_FIXES.md` "Finish selections").
6. ~~**One purchasing object**~~ — **built**: vendor orders are `purchase_orders` rows with `type: "vendor_order"`
   (`po_store.py`), migrated at start-up with the originals kept (`docs/DATA_MODEL_FIXES.md` "Vendor orders in purchase_orders").
7. ~~**Activities as records**~~ — **built**: `timeline_events`, one store for a record's notes, remarks, stages, calls,
   tasks and WhatsApp, read by the Activity timeline in its existing shape (`docs/DATA_MODEL_FIXES.md` "Timeline events").
8. ~~**MongoDB `$jsonSchema` validators**~~ — **built**: twelve collections, held back where stored rows fail, reported on
   Admin → Data check (`docs/DATA_MODEL_FIXES.md` "Schema validators").

## Claude prompt for the next phase

```
You are working in the MADIO CRM repo (FastAPI + MongoDB backend in backend/, React frontend in frontend/).
Read CLAUDE.md, docs/DATA_MODEL_FIXES.md and docs/END_TO_END_DATA_MODEL.md first and follow their rules:
every document carries tenant_id and division; every query goes through tenancy.scope and every write through
tenancy.stamp; new collections go in tenancy.TENANT_COLLECTIONS; business dates are IST; no unscoped find({}).
Divisions are Furniture, D&W and MAP — always call MAP "Madio Architectural Plasters".

Build the "Future phase" items in this order, one PR each, each with tests under backend/tests (mongomock_motor,
TestClient, synthetic data) and a section in docs/DATA_MODEL_FIXES.md:

1. opportunities: one per (lead_id, division), unique index (tenant_id, lead_id, division). Backfill from existing
   quotes using lifecycle.deal_key. Quotes get opportunity_id; stage/value/owner/close date live on the opportunity;
   pipelines (lifecycle.one_per_lead, sales_dashboard, analytics) read opportunities. Keep primary_division working.
2. payment_allocations (payment_id, invoice_id, sale_id, amount, date). A receipt may split across invoices;
   outstanding = invoice total − allocations. Backfill one allocation per existing payment with against_sale_id.
3. assets: one per installed order line (sale_id, order_line_id, project_id, opening_id, warranty_id, serial/location).
   Written when the Installation milestone is ticked. Service tickets get asset_id.
4. site_visits (project_id, type: survey|install|snag|service|applicator, scheduled_at, crew, status, photos) with
   measurements as children; D&W openings link to the survey visit; MAP applicator jobs are visits.
5. sample_approvals for Madio Architectural Plasters (project_id, shade, texture, sheen, area_sqft, approved_by,
   approved_at); an order line for MAP needs an approved sample.
6. Merge manufacturer_orders into purchase_orders (type field), keeping finance_lineage counting each cost once.
7. activities as one timeline collection (entity, entity_id, type, at, by_user_id) used by lead, customer, project.
8. $jsonSchema validators (validationLevel moderate) on customers, leads, quotes, sales, projects, payments,
   invoices, warranties requiring tenant_id, division and parent ids.

For each: add FK indexes to EXTRA_INDEXES, delete guards for new parents (pattern: CUSTOMER_CHILDREN /
_child_blockers, Recycle Bin), and an admin backfill route with a dry-run GET and a POST. Run
`python -m pytest tests -q` from backend/ before each commit.
```
