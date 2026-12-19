# MADIO CRM — Project Context

## Business
MADIO Group, Hyderabad (showroom: Kondapur). Three divisions:
- Furniture
- MAP (Madio Architectural Cluster, texture/acrylic paints)
- Doors & Windows (D&W)

All three follow the same workflow. MADIO sells and manages; manufacturing/
delivery partners (vendors) fulfil orders on MADIO's behalf.

## Roadmap
1. Go live for MADIO Group (tenant 1)
2. Onboard partner's interior design firm (tenant 2)
3. Commercialise as a multi-tenant SaaS product

## Stack and repo state (read before starting any task)
- **System of record:** Python (FastAPI) backend + MongoDB, React frontend.
  Multi-tenancy is built in `backend/tenancy.py`.
- Layout: `backend/` (FastAPI, deployed to Render via `render.yaml`),
  `frontend/` (React/CRA + craco + Tailwind, served by Cloudflare Pages:
  crm.madio.in production, staging.madio.in staging; `netlify.toml` is the old
  Netlify setup, being retired), `docs/` (PRD, module architecture, Mongo indexes, go-live
  checklist).
- History: commit `bc0af67` accidentally deleted the web stack from `main`; it
  was restored unchanged from `c04a55a` on `claude/madio-crm-context-q7nc4m`.
- `app/` is a separate Kotlin / Jetpack Compose Android scaffold (package
  `com.example.madiocrm`). Its `CrmRepository.kt` is in-memory only: no
  backend, persistence or tenancy yet. Don't treat it as the product.
- Configurable per-entity workflows: `backend/tenancy.py` (stage schema,
  defaults), `backend/workflow_rules.py` (transition checks + automations),
  `frontend/src/pages/Workflows.jsx` (builder), `frontend/src/hooks/useWorkflow.js`
  and `frontend/src/components/StagePath.jsx` (record-level Path). See
  `docs/WORKFLOWS.md`.
- Call Log (`calls` collection, `frontend/src/pages/Calls.jsx`) and the
  Analytics hub (`backend/analytics.py`, `GET /api/analytics/hub/{tab}`,
  `frontend/src/pages/Analytics.jsx`), and the division Sales Tracker
  (`GET /api/analytics/tracker`, `analytics.division_tracker`,
  `frontend/src/pages/SalesTracker.jsx`). See `docs/ANALYTICS_AND_CALLS.md` The hub's Overview / Collections / Expenses /
  Follow-ups / Projects tabs are `backend/analytics_plus.py` (`_analytics_plus` in `server.py`; spending needs the Cashbook / Invoices grant over all records).
- WhatsApp Business Cloud API (`backend/notifications.py`, webhook +
  `/whatsapp/conversations` in `server.py`, Inbox at `/whatsapp` —
  `frontend/src/pages/WhatsAppInbox.jsx`): credentialed outbound send +
  signature-verified, dedup'd, multi-tenant-ready inbound webhook; inbound
  messages open a `whatsapp_conversations` thread auto-matched to an
  existing customer/lead (else a new Visitor), with manual link/unlink
  (Customer/Project via `CustomerProjectPicker`, or a Lead), status/
  assignment and a reply endpoint, all behind the `whatsapp` Role grant.
  `notify()`'s own outbound sends (quote created, payment cleared, …) attach
  to an existing conversation (never create one) so they show in the Inbox
  thread too, not just `GET /journey/{phone}`. From a conversation: Make
  lead (`POST …/convert-to-lead`, once; a Visitor goes through
  `visitor_to_lead`) and a follow-up task (`POST …/tasks`, never category
  "Follow-up"); each also needs that module's create grant. Files: a
  customer's photo / document / voice note opens through
  `GET /whatsapp/messages/{id}/media` (fetched from WhatsApp, a copy kept in
  storage.py, never a public address; `media_file_url` stays server-side);
  staff attach a PDF / picture / Excel / Word file (`POST …/media`) or send a
  quotation's PDF (`POST …/quotation`, only to the person it was made for).
  Not live for any tenant yet (no real Meta credentials configured) — see
  `docs/WHATSAPP.md` for exactly what's built vs. planned before assuming
  more exists (template messages, historical import and AI fields are still
  unbuilt).
  WhatsApp composer (works without Meta: `wa_compose.py`, `POST /whatsapp/compose|sent`,
  `components/WhatsAppComposer.jsx` on lead / quote / customer / sales order pages; `{items}` names lines without prices, order messages never carry the balance; `lib/whatsapp.js` `whatsappHref` opens WhatsApp Web or the app): ready messages (Master Data,
  settings `whatsapp_templates`), logged on the record's `log` (kind `whatsapp`); quotation links
  `quote_shares` → public `/q/<token>` (`/public/quotes/{token}[/pdf]`), opens counted and logged as
  `quote-viewed` (not follow-up). Meta Cloud API chosen (no BSP): owner setup in `docs/WHATSAPP_META_SETUP.md`.
  Campaigns (AiSensy-style, `docs/WHATSAPP.md` "Templates, broadcasts and auto-replies"; `backend/wa_business.py`,
  `pages/WhatsAppCampaigns.jsx` `/whatsapp/campaigns`): Meta template messages (`whatsapp_wa_templates`, sync / submit
  need `WHATSAPP_WABA_ID`), Inbox Template button + 24 h window + tags + STOP; broadcasts (`whatsapp_broadcasts` +
  `_recipients`, sent by the dispatch loop, delivered / read / replied, send again to who didn't read); opt-outs
  (`whatsapp_optouts`, STOP / START); auto-replies (settings `whatsapp_auto_replies`); click-to-WhatsApp ad `ad_source`.
  Leads from WhatsApp (`docs/WHATSAPP.md` "Leads from WhatsApp", `backend/wa_lead_capture.py`, settings `whatsapp_lead_capture`):
  every new chat, the `#lead` tag, or a staff member's shared contact card (forwarded messages lose the number) makes a
  source-WhatsApp lead, deduped against open leads by phone, logged on the lead.
  Team inbox (`docs/WHATSAPP.md` "Team inbox", `backend/wa_inbox.py`): the whatsapp grant's scope applies to a chat's
  `assigned_to` (`_wa_scoped`; own = mine only); new chats handed out by lead owner then in turn by division (settings
  `whatsapp_routing`); saved replies (`whatsapp_quick_replies`); "waiting on us" timer (`awaiting_since`).
  Consent and follow-ups (`docs/WHATSAPP.md` "Consent", "Follow-ups"): `whatsapp_consents` (START adds, STOP removes;
  optional `whatsapp_consent.marketing_needs_optin`), every Marketing send goes through `_wa_marketing_block`; the Flows
  step `whatsapp_template` (`_wa_flow_template`) sends an approved template after a wait.
- Email campaigns (`docs/EMAIL_CAMPAIGNS.md`, `backend/email_campaigns.py` rules, `backend/brevo_client.py`, `pages/EmailCampaigns.jsx` `/email/campaigns`): admin + promoters only; architects/designers/builders (customers/leads behind admin switch `email_marketing.allow_customers`); Brevo marketing campaigns in daily-cap parts from the dispatch loop; `email_campaign_recipients`, `email_optouts`; typed words about landing price/cost/margin/cash refused; off until `BREVO_API_KEY` + `BREVO_SENDER_EMAIL`.
- Ask MADIO (`docs/ASK_MADIO.md`, `backend/ask_madio.py`, `components/AskMadio.jsx`): header assistant on every screen; reads only through the app's own API as the caller (in-process), strips cost/landing/margin/cash for non-promoters before the AI, proposes records and saves only on the person's Confirm via the screen's own POST/PUT; never deletes; logs to `assistant_log`. Default model Haiku 5.5 (`ASSISTANT_AI_MODEL`); optional free local model via `ASSISTANT_LOCAL_URL` (Ollama).
- Quotation drafts (`docs/QUOTE_DRAFTS.md`, `backend/quote_draft.py`, `components/QuoteDraftDialog.jsx`): "Draft from notes" on a lead and the Quotations list; typed or spoken notes → AI lines (names only, never prices/cost) → matched and priced through the app's own APIs as the rep (`_ask_caller`); saved only on Create via `POST /quotes` + `/quote-lines`; D&W price-list pricing only for cost + vendor-orders viewers; `QUOTE_DRAFT_AI_MODEL` (Haiku), `QUOTE_DRAFT_DAILY_LIMIT`. Step 2: photo of a sheet via `POST /quote-drafts/read-photo` on `QUOTE_DRAFT_PHOTO_MODEL` (Sonnet), never stored. Step 3: swaps on Create are learned in `quote_draft_memory` (validated real choices only; `GET /quote-drafts/memory`, admin-only `DELETE`).
- Activity timeline (`docs/ACTIVITY_TIMELINE.md`): one `ActivityTimeline` on leads, quotations (Activity tab) and projects:
  notes (`log`), remarks, stage changes, calls, tasks (open ones under "Upcoming & overdue") and WhatsApp, from
  `GET /activity/{entity}/{id}` (`backend/activity.py`; record opened by `_timeline_record`, calls / tasks via
  `_context_records`, WhatsApp with the Inbox grant). Log a call → `POST /calls`, New task → `POST /tasks` (`ref`/`ref_type`).
- Record pages (`docs/RECORD_PAGES.md`): shared Lightning layout `components/record/RecordPage.jsx` (highlights, Path, tabs in `?tab=`, side related lists);
  Leads first: `/leads/:id` (`pages/LeadPage.jsx`, `GET /leads/{id}/context`, list scope / divisions apply); `/leads?open=` redirects there.
  Quotations: `/quotes/:id` (`pages/QuotePage.jsx`, `GET /quotes/{id}/context`: lead, customer, order, project, invoices, POs, deal money; Edit lines → `/quotes/ws/:id`);
  version compare `GET /quotes/{id}/versions/compare` (`backend/quote_versions.py`; revise stamps `origin_line_id`).
  Sales orders: `/sales/:id` (`pages/SalesOrderPage.jsx`, `GET /sales/{id}/context`, `docs/SALES_ORDERS.md`): order products, challans,
  invoices, payments, POs, money, Activity (`LOG_ENTITIES` has `sale`), Contacts and Expenses.
  Amend order (`docs/SALE_AMENDMENTS.md`, `sale_amendments.py`, `components/AmendOrderDialog.jsx`): a converted order's lines,
  quantities, prices and terms change through `POST /sales/{id}/amend` only (special access `amend_sales` or `convert_quotes`),
  each kept in `sale_amendments`; value/GST/balance, stock held, order items, a draft invoice, project value and Earned
  incentives follow. Issued invoice, challan quantities, money received beyond the new value: 409.
  GST details (`docs/GST_DETAILS.md`, `backend/gst_details.py`, `lib/gst.js`, `components/record/GstDetailsCard.jsx`): quotes and
  sales carry gst_type / gstin / gst_legal_name / place_of_supply / is_igst (Dynamics 365 GST customer type + state pair);
  default from the customer card, carried quote → order → invoice; a converted quote's GST changes on the order (409).
  Architects: `/architects/:id` (`pages/ArchitectPage.jsx`, architect 360, `docs/ARCHITECT_360.md`): `GET /architects/{id}/context`
  (`backend/architect_360.py`): walk-ins by type, referred customers, leads, quotations, sales, OC payments (`commission_payouts`, `commissions` grant).
- Lead assistant (`docs/LEAD_ASSISTANT.md`, Leads → Lead assistant, `/leads/assistant`, `pages/LeadAssistant.jsx`): a chat (typed or spoken; browser speech-to-text en / hi / te)
  that gathers a lead by asking for what is missing, confirms, and also does "find a lead" and "my follow-ups". Each turn is `POST /assistant/chat` (`backend/lead_chat.py`;
  stateless, draft re-checked; reading text via `backend/voice_lead.py`: rules always, Claude too when `ANTHROPIC_API_KEY` is set). It never saves: on yes the screen
  makes the lead through the normal `POST /leads`. Audio files are not transcribed.
- Finance: money requests (`backend/expenses.py`,
  `frontend/src/pages/MoneyRequests.jsx`) paid out of Cashbook wallets;
  visitor-to-profit lineage, Deal P&L and Company P&L
  (`backend/finance_lineage.py`, `frontend/src/pages/ProfitLoss.jsx`). Petty
  Cash is read-only history. See `docs/FINANCE.md`. Petty cash (`docs/PETTY_CASH.md`): wallet spends carry `date` +
  project links, and need a receipt photo at the policy limit (refused without); approval is claimed in one write; statement `GET /cashbooks-statement`
  (`backend/petty_cash.py`); CRM-only wallets go to Tally as Payment / Contra vouchers through the outbox
  (`tally_connections.petty_mapping`, `POST /finance/tally/petty/queue`, REMOTEID `petty-expense|petty-topup`, not
  re-imported by `_ingest_money_vouchers`).
  Petty cash made easy (`docs/PETTY_CASH.md` "Logging a spend", "The wallet as a cash book", "Expenses on a record"): one spend sheet
  (`QuickExpenseSheet`, lookup `RecordLookup` → `GET /finance/link-lookup`), wallet cash book `GET /cashbooks/{id}/book` (opening /
  running / closing), pending spends editable `PUT /cashbook-entries/{id}`, no self-approval, Expenses related list
  (`ExpensesCard`, `GET /records/{project|quote|sale|lead}/{id}/expenses`) on project / quote / lead pages and the Sales Register.
  Decided 2026-12-08 (`docs/PETTY_CASH.md`): GST split only on a bill with the seller's GSTIN (`vendor_gstin`, `gst_amount`,
  `gst_igst`; input CGST/SGST/IGST in Tally; P&L via `finance_lineage.spend_cost`), project as Tally cost centre (outbox kind
  `cost_centre`, `petty_mapping.project_cost_centres`), a voucher deleted after it reached Tally flagged for the accountant
  (`deleted_in_crm`, `GET /finance/tally/petty/deleted`, never changed in Tally automatically; waiting ones `cancelled`).
- Flows (tenant-built automations: triggers incl. scheduled, conditions,
  multi-step actions, waits, run log): `backend/flows.py`, "Flows" section of
  `server.py`, `frontend/src/pages/Flows.jsx`. See `docs/FLOWS.md`.
- Approval processes (`docs/APPROVALS.md`): admin-built sign-off chains per record type (Flows → Approval processes;
  `backend/approvals.py`, "Approval processes" block of `server.py`, `approval_processes` / `approval_requests`). Up to 5
  steps (person / Role / submitter's manager / owner's manager / administrator), entry conditions, actions on approve and
  reject through the flow step runner. Record page `ApprovalBar`, inbox `/items-to-approve` (`pages/Approvals.jsx`, module
  `approvals`, an open page); one decision wins (409 otherwise); the fixed quote-discount / PO approvals are separate.
  Flows also gained Decision (if / else), Move to a stage, Update a related record, round-robin owner and Submit for
  approval (`docs/FLOWS.md`; `components/FlowSteps.jsx`). The GET cache in `lib/api.js` ignores `params`: put query
  strings in the URL or use `skipCache`.
- New module ids must also go in `MODULES_ADDED_AFTER_TRACKING` in
  `server.py` (tenants with a saved module list then see them switched on).
- Delivery go-live (`backend/operations.py`, routes in server.py's "Delivery
  go-live" block, tests in `tests/test_delivery_golive.py`):
  division-specific project checklists stored in `projects.milestones`
  (Furniture / D&W / MAP each have their own stage list; "Production" and
  "Installation"/"Application" names feed the customer journey), project
  costing + payment status (`PUT /projects/{id}/costing`), service & warranty
  tickets (`service_tickets`), Furniture/MAP site surveys (`site_surveys`; D&W
  keeps `dw_surveys`), the follow-up engine (`GET /followups/summary`) and
  project / customer 360 (`/projects/{id}/summary`, `/customers/{id}/overview`).
  These ride the existing `projects`/`leads`/`customers` permissions — nav items
  use `perm:` in `frontend/src/lib/nav.js` — so no account needs re-granting.
  Uploaded files are private: served only by `GET /api/documents/{id}/file`.
- Tally ← CRM refresh: `tools/tally_connector/` (runs on the office Tally PC,
  reads Tally's XML server, posts to `POST /api/tally/ingest` with a per-tenant
  connector key), `backend/tally_import.py` (validation/matching), "Tally →
  CRM" block in `server.py`. CRM inventory `qty` is the stock of record; Tally
  stock sits beside it as `tally_qty`. Tally invoices are read-only
  (`source="tally"`). Live link: `--live` mode (heartbeat `POST /tally/heartbeat`
  → online / Tally open on Finance → Tally, change counters, "Refresh now"),
  one-click `install_windows.bat` made on the Tally page (website copy built by
  `frontend/scripts/copy-tally-connector.js`), supplier balances
  (`tally_ledgers`) and purchase bills (`tally_purchases`, read-only, not P&L;
  admin/accountant only). Bank / cash ledgers linked to Cashbook wallets (`cashbooks.tally_ledger`, Finance → Tally) take
  balance + entries from Tally's Payment / Receipt / Contra vouchers (`money_vouchers`, `ti.cash_moves`; a payment whose bill
  matches a PO is recorded against it); the CRM can't write those wallets (`_refuse_tally_wallet`). See `docs/TALLY_CONNECTOR.md`.
- Inventory link: `GET /inventory/lookup` (product picker); quote lines carry
  `sku`; sales reserve stock, issued invoices issue it, cancelled ones return
  it; every movement goes through `_post_stock_move`, which keeps item `qty`
  in step. A qty typed on the item is written to the ledger as an Adjustment (`make_crud` `after_update` →
  `_inventory_qty_to_ledger`, `apply_qty=False`); `POST /stock-movements` with a `request_id` records once
  (`_STOCK_MOVE_LOCKS`). See docs/STOCK_FLOW.md "The stock ledger is the record of every change". An item whose every piece is held by sales orders reads Sold (`_sync_sold_by_orders`, `sold_by_orders` + `status_before_sold`, back on sale when pieces are free; STOCK_FLOW.md "Sold when the order holds every piece").
- Stock codes (docs/STOCK_SKU.md): a new stock item saved with SKU blank gets the next code in its division's series
  (division `custom_sku_prefix`, Business Settings → Divisions; MADIO MF / MAP / DW): `lc.sku_series` / `lc.next_sku`,
  handed out once by `_next_item_sku` (`record_counters` key `inventory.sku:<series>`, raised to the highest code in
  stock + Virtual Catalogue first). `GET /inventory/next-sku?division=` previews it for the Add Item form without
  claiming. Receive goods / stock document import suggest codes in the PO's division series (`_division_sku_seed`).
  Typed codes are kept; existing codes never change. Revamp plan: docs/INVENTORY_REVAMP_PLAN.md.
- File storage: `backend/storage.py`, `STORAGE_BACKEND=local|s3|sharepoint`.
  SharePoint goes through Microsoft Graph (app registration, client
  credentials) into `Documents/<SHAREPOINT_FOLDER>/<tenant>/<entity>/`
  (MADIO: `CRM Images and content`); setup in
  `docs/SHAREPOINT.md`, check with `GET /api/admin/storage/status`.

- Go-live data load: Admin → Go-live Data (`/admin/go-live`) reads MADIO's
  spreadsheets (`backend/go_live_import.py`), previews, then archives and
  replaces the company's business data (undoable; `data_resets`,
  `data_reset_archive`) and can add starter flows. See `docs/GO_LIVE_DATA.md`.
  The Receipts & Payments monthly sheets load as Cashbook wallets/entries
  (`_cash_books`; `pnl_exclude` marks transfers and PO-covered vendor
  payments). P&L is stated before GST (`lc.net_of_gst`, `po_net`, `mo_net`;
  sales carry `tax_total`). See `docs/FINANCE.md`.
- Store Walk (`/quotes/walk`, `pages/StoreWalk.jsx`): phone quoting in the showroom: floor filter
  (`lookup?floor=`, facets `floors` from item `location`), rooms → line `group`, one-save quote, PDF share;
  tabs In our store (`source=stock`) / Vendor catalogues (`source=virtual`), customer bar, products added by hand
  (form lines carry `specs` + a checked `image_url`).
- Stock on quotation lines: New Quotation, Store Walk and the workspace show "In stock" or, in red, "Only N free · lower by M"
  per stock line (`POST /quotes/stock-check`, `lc.stock_split`: available = on hand − order reservations, same item shared
  across lines; never on the PDF). `lib/useStockCheck.js`, `StockSplit`. See `docs/QUOTATIONS.md`.
- Never more than is free (`docs/STOCK_FLOW.md` "Never more than is free", `lc.stock_over`, `server._stock_shortfalls`): a stock-checked
  line (`_stock_checked`; sets as their pieces) can't ask for more than on hand − order holds: quote lines (`normalize_quote_line`, only
  when a sku's quantity goes up), the Quotations form / Store Walk (`_check_form_lines_stock`, before any line is written), conversion
  (`_create_sales_order_and_project`), amendments (beyond the order's own hold) and issuing an invoice (+ its order's hold, capped by
  the pieces at its site): 409 with a plain-text detail. Kit drafts (`_KIT_DRAFT_QUOTE`) are checked at conversion.
- D&W vendor estimates (`docs/DW_VENDOR_ESTIMATES.md`, `backend/dw_vendor_estimate.py`): the quote workspace's Vendor pricing bar
  (cost viewers) reads AlDoor's estimate .xlsx into mm lines (vendor rate = `cost_rate`), markup 1.1 – 2.0 (`preset.markup_range`)
  per quotation (`quote_costings`, `PUT /quotes/{id}/markup`) or per line (`quote_lines.markup`); line → quotation → division default;
  a Procurement vendor quote can set the MFG rates (`/quotes/{id}/vendor-costs/from-rfq`). `QUOTE_LINE_COST_FIELDS` are redacted.
- D&W manufacturer price lists (`docs/DW_PRICE_LISTS.md`, `backend/dw_price_list.py`, `dw_price_lists`, Procurement → Manufacturer
  price lists `/procurement/price-lists`): Excel template made from Master Data (`GET /dw-price-lists/template.xlsx`), filled sheet read
  and checked (`/dw-price-lists/read`), loaded per vendor (one Current, older Replaced, Remove brings the previous back); the Vendor
  pricing bar prices a quotation's openings from it (`/quotes/{id}/vendor-costs/from-price-list`, most exact row wins). Cost viewers +
  `vendor-orders` grant.
- Furniture quotes can print as a picture price list (`quote.print_layout =
  "pricelist"`, line `mrp` before GST beside the offer rate).
- Connected records: every record carries `customer_id` (and `project_id`
  where it applies), kept right by `backend/relations.py` (`link` on every
  save and conversion, `propagate_customer` for live copies, `backfill` once).
  Quotations/orders/invoices/payments keep a snapshot of name/phone. Customer
  and project pages (`/customers/:id`, `/projects/:id`, `GET
  /customers|projects/{id}/context`), `CustomerProjectPicker`, and per-column
  list filters (`useColumnFilters` + `ColumnFilters`). See
  `docs/CONNECTED_RECORDS.md`.
- People and partners: each staff member has their own login; seeded role
  logins carry `shared_login` and are left out of staff pickers
  (`StaffPicker`, "Handled by / Assigned to"). Vendors have `vendor_type`
  (Supplier / Applicator / Manufacturer; Master Data); projects carry a
  partner (`partner_id`, role Applicator for MAP else Supplier). Supplier
  names stay admin/accounting-only; applicator names are shown.
- Pricing: landing price (`cost`) is visible to admin, accountant and users
  with `can_view_cost` (Role Manager — e.g. the Furniture Manager), gated in
  `_can_see_cost_prices`. Every stock / catalogue price (`mrp`, `price_tiers`, `cost`) is before GST; GST is
  added only on the quotation / invoice (a stock line's rate = the MRP or break as it stands; never ÷ 1.18;
  `docs/QUOTATIONS.md` "Stock prices are before GST"). Stock items carry quantity price breaks
  (`price_tiers` [{min_qty, price}], MRP basis); quotation/invoice lines
  picked from stock (`price_auto`) take the break for their qty
  (`lc.tier_price`, server-side); a typed rate turns it off.
- Starter flows switch on once at startup for a company with none
  (`go_live_auto_starter_flows`, run key `starter-flows-1`).
- Branding: MADIO's logos ship in `frontend/public/brand/madio/` (app: `madio.png` wordmark in the top bar, menu drawer,
  login and printed invoices; `furniture.png`, `map.png`, `dw.png` on Home, the quote workspace, Sales Tracker and
  delivery challans) and `backend/assets/brand/madio/` (quotation, delivery challan, catalogue and PO PDFs via the
  division preset `logo`; `madio.png` when a PO has no division). `lib/brand.js` + `components/BrandLogo.jsx`: another
  company shows its own `logo_url` (Business Settings, also per division) or a letter mark, never MADIO's.
- UI shell: since 2026-11-12 the Salesforce Lightning-style shell is the default (`components/lightning/*`, tabs from `lib/apps.js`; staff are Salesforce-trained); `REACT_APP_UI_SHELL=modern` restores the previous "modern" shell (`components/modern/*`: top bar with search + reminders over a grouped
  sidebar whose order is set by daily use, `lib/navModel.js` `SECTIONS`; below 1024px a drawer plus a bottom tab bar
  `MobileTabBar` with the person's four most-used pages, `QUICK_IDS`). A page can be folded into another screen
  instead of keeping its own sidebar row (`navModel.js` `HIDDEN_FROM_SIDEBAR` — Follow-Up Alerts into Daily
  Planner's own panel; Tasks, Meet Planner, Lead Follow-ups and Work Scheduler behind Daily Planner's shared tab
  strip, `components/PlannerTabs.jsx`) — still its own route, tests and permission grant, just not a separate
  menu click. In the Lightning shell a tab stands for a whole job (`lib/apps.js` `TAB_GROUPS`, `tabsFor`, `activeTabId`,
  `appForPage`): Daily Planner (Tasks, Meet Planner, Work Scheduler), Leads (Lead Follow-ups, Call Log), Quotes (Pipeline,
  Quote Follow-ups, Quote Builder), Contacts (Customers, Architects), Catalogues (Virtual Catalogue, Architect Studio, Vendor
  Brochures); the others are reached from the strip under the page header (`components/SectionTabs.jsx`, mounted on each
  page of a group) and keep the tab lit. Sales is ten tabs; a new page in a group needs the strip mounted on it.
  See `docs/NAVIGATION.md`.
  Each person can switch Top (Lightning) / Left (modern) in the account menu: `lib/menuLayout.js` `useShell()` replaces the
  build-time `IS_LIGHTNING` / `IS_MODERN` checks, saved as `users.ui_prefs.menu_layout` (`PUT /me/preferences`) + a browser copy.
  `=sidebar` the older one. `Topbar` renders each page's header.
- Master data lists: `PICKLISTS` in server.py (lead sources, project types,
  task categories, service types, architect types, D&W opening types /
  frames / glass / hardware finishes, stock categories, units), stored per
  company in `settings` key `picklists`, edited in Master Data → Lists
  (`PUT /picklists/{key}`, admin), read with `usePicklists` /
  `PicklistSelect`. Saves are checked (`_check_picklists`, map
  `PICKLIST_FIELDS`); unchanged old values are never re-checked; an empty
  list accepts anything. Project architect is picked from Architects
  (`ArchitectPicker`, `architect_id`).
- Catalogues (Sales → Catalogues, `/catalogues`): price lists / brochures /
  shade cards, one Current version each (`family_id`, `version`); files
  uploaded (storage.py) or linked from SharePoint `<tenant>/catalogues/` (read
  live); `audience` external / internal / restricted (landing-price holders);
  public share links `/c/<token>` (`GET /api/public/catalogues/{token}`, no
  login) that follow the latest version, expire, can be stopped, count views.
  `backend/catalogues.py`, `catalogues` + `catalogue_shares`, rides the
  `documents` permission and `quotes` page grant. See `docs/CATALOGUES.md`.
  Send brochure (`components/SendBrochureButton.jsx`) on quotation / architect pages and Architect Studio: the share
  dialog with the newest external *Brochure* catalogue pre-picked (`pickCatalogue`) and the person filled in.
- Brochure rebrand (`docs/BROCHURE_REBRAND.md`, Catalogues → Rebrand a partner brochure, `/catalogues/rebrand`, `pages/BrochureRebrand.jsx`):
  a partner's finished PDF (MAP: Aarka Paints / Heuristic Formulations) edited in place by `backend/brochure_rebrand.py` (their name reworded
  in the brochure's own font, contacts / logos / links / metadata out, the division logo and contact lines in; covers drawn in the browser,
  `lib/patches.js`, for marks inside photos); `brochure_rebrands` jobs, saved as a catalogue `origin: "rebranded"`; names and removed logo
  hashes remembered in settings `brochure_rebrand` (and covers, by photo hash). Fallback faces in `backend/assets/fonts/brochure/` (Poppins, OFL).
  "Our look" (`backend/brochure_look.py`): our cover / back cover replace theirs (their own photo, MAP-catalogue style: white logo, script
  title, brand-colour back with QR + contacts), logo + gold tab on inside pages, partner codes → ours (ASL → MSL); fonts Barlow Semi Condensed + Sacramento in `assets/fonts/map/`.
  Names in Hindi / Telugu (`brochure_scripts.py`, by sound); logos / names inside photos found by Claude when `ANTHROPIC_API_KEY` is set (`brochure_finder.py`). Print copy with 3 mm bleed + crop marks (`brochure_print.py`, `file?which=print`); MAP website www.madio.in/map.
  Paint buckets shown black (box mode `black`, `brochure_bucket.py`: cut out from the background, photo replaced in `_blacken_buckets`; finder kind `bucket`).
- Stock & incoming catalogue (`docs/STOCK_CATALOGUE.md`, Catalogues → From stock & incoming, `/catalogues/stock`,
  `pages/StockCatalogue.jsx`): stock free to sell (on hand − reserved) plus what is still to arrive on Issued POs
  (`backend/stock_catalogue.py`, `GET /stock-catalogue/items`, `POST /stock-catalogue`), printed by `catalogue_pdf.render`
  with In stock / Arriving by … labels; saved as a catalogue `origin: "stock"`, "Make again" follows today's stock.
  First page = About (`intro`) + "In this catalogue" (`stock_catalogue.summary`), no product pictures (they start on page 2;
  `render(intro=, summary=)`); logo watermark on every picture; each made catalogue (stock or Virtual Catalogue) also gets a
  PowerPoint copy (`catalogue_pptx.py`, `pptx_url`, `GET /catalogues/{id}/pptx`).
- Stock clearance combos (`docs/CLEARANCE_COMBOS.md`, Catalogues → Clearance combos, `/catalogues/clearance`,
  `pages/ClearanceCombos.jsx`): sets made from free Furniture stock (dining table + N chairs, bed + mattress, sofa + coffee
  table, bed + mattress + 2 side tables; `backend/clearance_combos.py`), oldest stock first, priced under the admin's bands
  (default ₹1 / 1.5 / 2 lakh) at a target margin on landing cost, never below the lowest margin (`settings.clearance_combos`).
  Saved in `clearance_combos` (`CLR-0001`), rebuilt on page open when 30 min old, every 3 h by the dispatch loop, and on
  settings change; a combo whose pieces sold goes Sold out (never deleted); Hidden and a typed price survive rebuilds. Cost
  and margin only for landing-price holders, never stored on the combo. One-combo offer sheet PDF, WhatsApp text, draft
  Furniture quote (one line per piece, discount to the offer price), and an offer catalogue (`origin: "clearance"`)
  made again whenever a rebuild changes the combos. Nothing is shared or published by itself.
- Vendor brochures → Virtual Catalogue (`/vendor-brochures`, `/virtual-catalogue`):
  - vendors' own brochures are catalogues with `origin: "vendor"`, always
    restricted and never shared (nav item `costOnly`);
  - importing one (`backend/vendor_catalogue.py`, pypdf) takes out the
    vendor's name, contacts, sales copy and logos, and after review makes
    `virtual_items`: MADIO codes `MV-0001`, MADIO price = vendor price ×
    markup, re-import updates in place;
  - virtual items are quoted (lookup `virtual: true`, `_products_by_sku`)
    but are never stock (no reservation, issue or stock value);
  - pages are read as one product each, or as a grid of coded captions
    (shade cards: positions from pypdf's drawing instructions); labels on
    their own line, "2,80,000/-" prices, divider pages, running titles;
  - MADIO-branded catalogue PDF (`backend/catalogue_pdf.py`, catalogues with
    `origin: "generated"`, `layout` products | swatches, regenerate = next
    version);
  - mockups and render kits (`backend/mockups.py`: cut-out / room / wall /
    framed);
  - also imported from a pasted list or products tagged in the PDF viewer
    (`POST /vendor-catalogues/rows`, `parse_rows`; PDF.js self-hosted in
    `frontend/public/vendor/pdfjs/3.11.174/`); items carry `dimensions`,
    `lead_time`, `moq`, `sale_terms` (size mirrored as the `Size:` spec line);
    import markup = `catalogue_markup` (Master Data → Quotations, MADIO 2.6);
  - showroom: the page opens with the quotes, visitors or leads grant
    (`canAccess` takes a list); zoom, WhatsApp text, quotation / estimate
    builder (quotes go through the normal quote APIs), and `shortlist` on
    leads / visitors (server-owned, `/shortlist/{lead|visitor}/{id}`).
  See `docs/VENDOR_CATALOGUES.md`.
- List views (`docs/LIST_VIEWS.md`): Leads and Customers have a Lightning-style view switcher
  (`components/ListViewPicker.jsx`, `hooks/useListViews.js`): built-ins Recently viewed (`/recent-views`,
  `recent_views`), My open leads / Open customers / Balance due, All; saved views (`/saved-views`: filters +
  `layout` table|board; only an admin shares) and a table / Kanban toggle (Customers' board by workflow stage).
- New leads not contacted (`docs/LEAD_RESPONSE.md`): live leads get server-owned `response_due_at` /
  `response_escalate_at` in working hours (`lead_response.py`, settings key `lead_response`); calls, person-sent WhatsApp,
  call/visit log entries and stage moves set `first_contacted_at` (`_lead_mark_contacted`); `run_lead_response_checks` every
  10 min gives the owner, then the manager, a High "Lead response" task. Imports get no clock. UI: `ResponseChip`, the
  "New, not contacted" Leads view, Daily Planner `not_contacted`, Business Settings `LeadResponseSettings`.
- Leads paging (`docs/LEADS_PAGING.md`): `GET /leads?page=&size=` (size ≤ 200, default 50) filters, searches, sorts and counts on the
  server (`lead_paging.py`, `_leads_page`) and answers `{rows,total,page,size,value_total[,stages]}`; without `page` the old full
  list is unchanged. `GET /leads/filter-options` feeds the column filter choices. Leads.jsx never loads every lead: the table
  pages by 50, the board reads per-stage counts (`facets=stage`) and 20 cards a column with Load more.
- Bulk actions (`docs/BULK_ACTIONS.md`): `POST /leads/bulk {ids ≤ 200, action owner|stage|follow_up|team, value}` saves each lead
  through make_crud's own update (returned as `_LEADS_CRUD["update"]`), lists skipped leads with the reason, gives every
  audit row one `batch_id`, and holds back customer messages while `_BULK_BATCH` is set (`_held_in_bulk`). Owner change
  moves the lead's open tasks. `POST /visitors/bulk` and `/quotes/bulk` (owner, stage; quotes refuse Won) run the same
  `_run_bulk` from `_BULK_LISTS`. UI: `components/BulkActionBar.jsx` (shared), `LeadBulkBar.jsx` (Leads, Follow-ups),
  `ListBulkBar.jsx` (Walk-ins, Quotations), `lib/bulk.js`.
- Colour coding (`frontend/src/lib/statusColors.js`): every stage / status pill (`StageBadge`), kanban accent and due date reads by meaning,
  Salesforce picklist colours (`toneOf`: new / working / proposal / closing / moving / won / lost / hold; a workflow's closed stage wins:
  won green, else red), `.tone-*` classes in index.css (4.5:1+); due dates `dueState` + `DueDate` (overdue red, today amber, row bar
  `row-flag--*`); `ColorKey` popover on Leads, Quotes, Pipeline. New status words go in `RULES`.
- Reminders: tasks carry `due_time` + `remind_minutes`, meetings
  `remind_minutes` (default 15); `GET /reminders` lists the signed-in
  person's timed tasks/meetings (yesterday–tomorrow) and `ReminderCenter`
  pops them up on any screen (snooze/dismiss kept per browser; optional
  desktop notifications).

- E-way bills and company GST (`docs/EWAY_BILL.md`, `backend/eway_bill.py`, Invoices → truck, Master Data → Company & GST):
  one per issued invoice or delivery challan in `eway_bills` (`invoice_id` or `challan_id`); challans valued at the order's
  selling rates, never landing price; NIC bulk JSON from `POST /invoices/{id}/eway-bill/export` and
  `/delivery-challans/{id}/eway-bill/export`; expiry flag on `GET /eway-bills?kind=`; `eway_provider.py` is the GSP seam; office settings carry
  legal name, PIN, bank/UPI, signatory, `dispatch_places`, `eway_threshold`; `PUT /settings/office` merges and validates.
- Payment split (`docs/PAYMENT_SPLIT.md`, `backend/payment_split.py`, sales order → Payment split): planned bank and cash
  parts of the full order value with GST (must add up to `value`), `sales.payment_split`, special access `split_payments`;
  receipts carry `utr` (shown on the order's payment rows); cash-limit warnings (₹2 lakh, Income-tax Act 2025 s.186, old s.269ST: per order and per customer per day) on the card and in `POST /payments` `warnings`.
- Customer statement (`docs/CUSTOMER_STATEMENT.md`, `backend/customer_statement.py`, customer page → Statement): Tally-style
  party ledger for a period; sale debited at value + credited (its invoice not counted again), standalone Sent/Paid invoices,
  credit notes and receipts credited, refunds debited; paise sums; gated like receivables ageing (company-wide RECEIPT_MODULES).
- Year end (`docs/ANNUAL_REPORT.md`, `backend/annual_report.py`, Profit & Loss → Year end): two runs of
  finance_lineage.company_pnl (chosen FY, and the year before; a year in progress against the same dates a year earlier),
  lined up per P&L line with change; collected = payments In − Out/Refund by date; Cashbook view on all records.
- Creditors (`docs/PAYABLES.md`, `backend/payables.py`, Outstanding → Creditors): committed POs (po_payable) and counted vendor
  orders (finance_lineage rule: one linked to a committed PO is on the PO), paid = vendor payments + cashbook outs naming the PO
  without vendor_payment_id / manufacturer_order_id + vendor-order payments; aged from first bill date, unbilled = on order,
  paid ahead = advance; vendor statement reuses customer_statement.build; cashbook view company-wide; mask_other hides vendor
  orders and linked POs, no view_cost hides POs with a cash part (both counted as `hidden`).
- Credit notes (`docs/CREDIT_NOTES.md`, `backend/credit_notes.py`, Invoices → ↶): against a Sent / Paid invoice, CN/FY/NNNN; returned pieces
  back on the shelf (`Return`, `ref_credit_note_id`), invoice `credited` (balance = total − credited − paid), the order's `value` /
  `tax_total` lowered; refund due paid back as a Refund payment, which now takes money off the order (`sale_paid_applied`). Issued
  invoices are locked (`_refuse_issued_invoice_change`). Recycle bin (`docs/RECYCLE_BIN.md`, `/admin/recycle-bin`): `make_crud` and
  payment deletes keep a copy (`recycle_bin`, admin restore); issued invoices, busy orders and converted quotes can't be deleted.
- Delivery Challans (`docs/DELIVERY_CHALLANS.md`): against a sales order, quantities only, partial deliveries
  (pending = ordered − on open challans); Draft → Dispatched (vehicle/driver, share link for WhatsApp,
  `GET /api/public/delivery-challans/{token}`) → Delivered (received by, signed-copy photo); stock is NOT moved
  (the invoice issues it). `delivery_challans.py`, `delivery_challans` collection, rides `sales`; order
  `delivery_status` is server-owned.
- Second company + switcher (`docs/LINKED_COMPANIES.md`): Lucente Kitchens is its own tenant (Add company in
  Business Settings, `POST /tenants` with branding/divisions). Platform owner links a person's accounts
  (`users.linked_user_ids`, mutual); `POST /auth/switch/{id}` signs in to the linked account (`OrgSwitcher`).
  Lucente quote preset: Kitchens/Wardrobes, 50/40/10 plan.

- Contacts (`docs/CONTACTS.md`, Customers → Contacts, `/contacts` list view, record page `/contacts/:id` `pages/ContactPage.jsx` + `GET /contacts/{id}/context`): one card per person (one per phone,
  `phone_key`) with roles customer / architect / vendor / referrer (`customer_id`, `architect_id`, `vendor_id`, `referrer_note`).
  Step 1 of 2: customers and architects keep their records and carry `contact_id`; saving either runs `_contact_sync` (a new card
  takes the record's id); editing the card writes back to both; "Add a role" makes the record through the screen's own create
  (`make_crud` returns `{"create"}`, `_PRESET_ID` gives it the contact's id); admin link-up `GET|POST /contacts-backfill` (exact
  phone only). Rides the customers / architects grants. Step 2a (admin, `GET|POST /contacts-align`, `/contacts-align/undo`,
  `contacts.plan_alignment`, `contact_merges`): one id per person, the customer's id kept, a moved architect's links rewritten
  (`contacts.ARCHITECT_REFS` + documents / people tables); owner runs it after a backup. Step 2b: Contacts is the tab (Customers and
  Architects on its strip, `TAB_GROUPS.contacts`), counts `GET /contacts-summary`, role details on rows (`_with_role_details`), create
  with `roles`, architect fields edited on the card, unlinked customers / architects linked on open (`_contacts_autolink`).
  Duplicates (`docs/CONTACTS.md` "Duplicates"): link-ups and card saves take turns (`_CONTACT_LOCKS`); Tally debtors also match
  by phone (`_tally_customer_by_phone`); admin clean-up `GET|POST /contacts-dedupe` (+ `/undo`, `contact_dedupe.py`,
  `dedupe_runs`) merges customers sharing a number (records follow) and folds repeated / duplicate cards.
  Related contacts (`docs/CONTACTS.md` "Related contacts", Salesforce Account Contact Relationship): `contacts.relations`
  [{type customer|architect, id, role, source}]; alternate contacts / architect alternate_contacts / record_contacts moved onto
  cards by the admin run `GET|POST /contacts-related` (+ `/undo`, `contact_relations.py`, `contact_merges` kind "related");
  the old fields and the People list are hidden, never deleted. Walk-ins read open to every division (`DIVISION_READ_OPEN`).
- Contacts on every record (`docs/CONTACTS.md` "Contacts on every record"): leads / quotations / sales / projects carry a server-owned
  `contact_id` (`_fill_contact_lookup` in `_link`; customer's card, else the number's); Contacts related list (`ContactRolesCard`,
  `/records/{entity}/{id}/contact-roles`, extra people = card `relations` of type lead|quote|sale|project|visitor); orders and
  projects carry the deal's architect (`_deal_architect`); a typed-in sale gets its project (`_project_for_sale`); backfill run key
  `contact-lookups-1` (admin `POST /contacts-record-links`).
- Customer → architect (`docs/CONTACTS.md` "Customer → architect"): `POST /customers/{id}/change-to-architect` (Change record type;
  Customers or Architects edit) links / makes the architect, marks the customer `record_type: "architect"`, keeps every link, logs
  `record-type` on their leads / quotations. Many at once from the Customers / Contacts lists (tick rows → Change to architect,
  `POST /contacts-bulk/change-to-architect`, per-row changed / skipped / failed). Search boxes drop "+91" (`lc.search_digits`, `phone_search_regex`; frontend `matchesSearch`).
- People extras (`docs/PEOPLE_DATES.md`): birthday / anniversary / special dates on customers and architects
  (`birth_date`, `anniversary`, `special_dates`, deliberately outside the models so form saves never touch them),
  photos (`profile_photos`), links between people (`people_links`), dashboard calendar
  (`GET /people/upcoming-dates`). `backend/people.py`, `PersonProfilePanel`, `SpecialDatesWidget`.
- Sign-in (`docs/LOGIN_SECURITY.md`): username or email + password (10+ letters and numbers, `auth.password_problem`), or
  Sign in with Google (`GOOGLE_CLIENT_ID`, `POST /auth/google`, verified email = the staff account's email). A 4-digit
  PIN works once: that session (`amr=pin`, or a temporary password `must_change_password`) may only
  `POST /auth/set-password` (`auth.password_setup_required`), which deletes the PIN. The login screen lists no accounts
  (`/auth/roles` = []). Never return a user without `auth.public_user` / `auth.NO_SECRETS`. Tests run with
  `ALLOW_PIN_SESSIONS` on unless a module sets `STRICT_PASSWORDS = True`; HTTP scripts sign in via `tests/e2e_signin.py`.
- Signed-in devices (`backend/sessions.py`, `sessions` collection, token `sid`): account menu lists and ends
  sessions, "sign out of all other devices" (`users.sessions_revoked_at`), admin "Sign out everywhere",
  `POST /auth/logout` ends the session server-side; "This is a shared computer" at sign-in → idle sign-out after
  `settings.security.idle_signout_hours` (Role Manager, default 4; browser `IdleSignOut` + server `sessions.check`).
- Payment reminders (`docs/PAYMENT_REMINDERS.md`): invoices (due date, else invoice date) and project payments owed →
  `payment_reminders.plan` (before / due / overdue / over 30 days; every N days, at most M, settings `payment_reminders`);
  Accounts Desk panel opens WhatsApp click-to-chat and logs `payment_reminder_log`; automatic sends (`run_payment_reminders`,
  10:00 IST) only when WhatsApp is connected and `auto` is on.
- Customer feedback (`docs/FEEDBACK.md`): a project moving to Completed gets one `feedback_requests` row (`_feedback_on_close`);
  public `/f/:token` (`GET|POST /public/feedback/{token}`, 1–5 stars once, Google review link at 4+, settings `feedback`);
  project page card, Delivery → Customer Feedback (`/feedback`, projects grant).
- Sales dashboard (`docs/SALES_DASHBOARD.md`): `pages/SalesDashboard.jsx` (Home's Sales figures tab, `/sales-dashboard`) (`GET /dashboard/sales?period=&who=`,
  `sales_dashboard.build`): walk-ins / leads / quotations / follow-ups / sales vs the period before, funnel, trend; `who` me / team,
  all or one person for admins and all-records Roles. Company view at `/overview`.
- Staff names on records (`docs/STAFF_NAMES.md`, `staff_names.py`): walk-ins / leads / quotations / orders keep one owner per record (a staff
  account, Salesforce OwnerId) plus optional `team_credit` [{id, name, pct}] (Salesforce splits / Dynamics sales team; owner included, ≤3, adds to 100),
  set with `components/TeamCredit.jsx` and checked on save (`staff_names.shape_owner`, called from `_stamp_owner_id`). Settings `staff_names`:
  confirmed old spellings (`aliases`) and `strict` (new names must be staff). The scorecard groups by account and splits money by share.
  `tools/staff_names_migrate.py` applies an owner-confirmed mapping (dry run by default, `--undo RUN_ID`); never run without the owner's yes.
- Sales dashboards (`docs/SALES_DASHBOARDS.md`, `/dashboards`, `pages/SalesDashboards.jsx`): Lightning donut components for leads / walk-ins /
  quotations by division, person handling and status (walk-ins also visitor type); filters date / division / status / person, count or value;
  a slice opens its records (`GET /dashboard/charts[/records]`, `dashboard_charts.py`), within the Role.
  Scorecard on top (`dashboard_scorecard.py`, `components/dashboards/Scorecard.jsx`): metric tiles vs before, walk-in funnel, trend, per-person scorecard,
  every number → `GET /dashboard/charts/metric`; visitor type filter follows lineage (walk-ins → their leads → quotations).
  Partner analytics (special access `view_company_analytics`, admins + starter permission set "Partner analytics"): whole-company figures, sales / collections / balance tiles, By division table; read-only.
  Home (`/`) opens on them for everyone with leads / walk-ins / quotations (`pages/HomeDashboards.jsx`, strip `components/home/DashboardTabs.jsx`:
  Dashboards · Sales figures · Company overview); accounts desk and Role Manager launch pages unchanged.
- Quotation numbers are auto-numbers (`docs/QUOTATIONS.md` "Quotation numbers"): `AF-YYMM-NNN` given on save by
  `server._next_quote_no`: YYMM = this month, NNN one running number across months (AF-2611-231 -> AF-2612-232;
  per-company atomic counter `record_counters` key `quote_no:AF`, raised to the latest month's highest used number);
  never typed (a sent number is ignored on create, a changed one refused on edit); history loads keep theirs.
  Prefix per company (MADIO AF, Lucente LK, else tenant initials; admin edits `quote_settings.quote_no_prefix` in
  Master Data → Quotations), one counter per prefix (`quote_no:<PREFIX>`).
- Quote versions (`docs/QUOTATIONS.md` "Versions and saved PDFs"): `?version=N` on the PDF / Excel routes; Revise keeps the outgoing
  version's PDF and conversion keeps the final one in Documents (`_keep_quote_pdf`, `quote_version` / `quote_pdf`); `POST /quotes/{id}/final-pdf`.
- Copy a quotation (`docs/QUOTATIONS.md` "Copying a quotation"): `POST /quotes/{id}/copy` (`quote_copy`, optional `customer_id`)
  makes a new quotation via `_QUOTE_CRUD["create"]` with the current version's lines; history (order, approval, log, cash
  split, team credit) never copies; stock checked first; `copied_from_id` / `copied_from_no` shown on the record page.
- Payroll reads attendance like the muster (`docs/ATTENDANCE.md` "Attendance and salary", `api_hr._attendance_breakdown`): kiosk
  correction, else Attendance check-in vs shift, else leave (LOP unpaid), holiday / weekly off paid, else LOP; monthly = payable days,
  daily = worked days.
- Phone numbers (`docs/PHONE_NUMBERS.md`): walk-ins, leads, customers, architects and contacts keep `phone_country_code` (default +91) beside
  `phone` (bare national digits) = E.164; every save goes through `server._phone_for_country_or_400` → `lc.split_phone` (+91 = Indian mobile,
  else 6-14 digits; a typed "+971 …" takes +971). Screens: `components/PhoneField.jsx` on every person form (also the configurable forms'
  `phone` field, `lib/forms.js` `hasCountryCode`); shown with `displayPhone`, dialled with `telHref` / `PhoneLink` (tel:+91…); WhatsApp
  links `waNumber(phone, code)`. Older numbers: Admin → Data check → Phone numbers (`/admin/phone-numbers`, `phone_cleanup.py`, undo).
  Lookups match digits, never the text (`lc.phone_regex`, frontend `phoneMatches`): "+91 98851 62668" is found by 9885162668;
  `/customers/search` also finds a customer through their lead / walk-in / contact / quotation and, with `people=1`, people with no customer card (PHONE_NUMBERS.md "Finding a number").
- Accounts Desk (`docs/ACCOUNTS_HOME.md`): `GET /accounts/desk` (`accounts_desk.py`), `pages/AccountsHome.jsx`; `/`
  opens it for money-only logins. Menu items also need the Role grant for the module their data uses
  (`PAGE_MODULES` in `AuthContext`); `canCompanyWide` mirrors the server's `company_wide`.
- Products added by hand to a catalogue-style quotation (Furniture / Kitchens / Wardrobes) get the next MV code as `sku` and
  `model_no` and a Virtual Catalogue item (`origin: "quote"`, `_give_hand_product_code`, line `hand_code`); D&W / MAP
  lines never; partner products print their MV code as model number (`docs/QUOTATIONS.md` "Products added by hand get an MV code").
- Quote lines with an `sku` keep a copy of the product picture (`_fill_line_picture`, ≤600 px); the PDF prints it.
- Stock pictures (`docs/STOCK_PICTURES.md`): every picture goes through `pictures.prepare` (rotate, flatten, optional
  auto clean-up: trim border / contrast / sharpen; JPEG ≤1000 px, never enlarged). Up to 8 per item in `images`, first
  mirrored in `image_url`; gallery routes `/inventory/{id}/pictures`; bulk upload matched by file name
  (`/inventory-pictures/match`); an empty `image_url` on edit keeps the pictures. "Take photo" (back camera) on the gallery and the new-item form; pictures are shrunk on the phone first
  (`lib/image.js` `shrinkForUpload`, ≤1600 px JPEG). Go-live "Reload sharper" replaces
  only small (<400 px) main pictures.
- Read vendor document (`docs/PO_READER.md`): `POST /purchase-orders/read` turns a vendor's PDF / Excel (.xlsx,
  .xls, .csv: `po_reader.sheet_rows` + `read_sheet`, heading row or PDF-style text) / photo into a draft PO
  (nothing saved; `po_reader.py`). Text PDFs on the server (pypdf); photos/scans via Claude only when
  `ANTHROPIC_API_KEY` is set. Vendor matched within the tenant by GSTIN, then printed name.
- Purchase order import (`docs/PO_IMPORT.md`, Purchase Orders → Import from book, admin): adds the POs in MADIO's Purchase Order
  workbook without replacing anything (`backend/po_import.py`, `POST /purchase-orders/import/preview|apply`): preview first, a PO
  number already there is skipped, vendors matched by name else made, stock ignored. New POs then continue the book's own series
  (`lifecycle.next_po_no`: `AF/26-27/179`), else `PO-YYMM-NNN`.
- MAP order sheets (`docs/ORDER_SHEETS.md`, Purchase Orders → Order sheets, `/purchase-orders/sheets`, inventory grant): the
  team's Excel-style material order (S no | Finish | Colour | Material Quantity | PO no, note row). `order_sheets` (OS-YYMM-NNN,
  `backend/order_sheet.py`, routes `/order-sheets`); each save writes rows onto POs by the PO no column through the PO's own
  create/update (blank: one new Draft PO; a received / cancelled / other vendor's PO is refused with nothing written). PO lines carry
  finish, colour, materials, sheet_id, sheet_row_id; `order_sheet_id` on a PO is written only by the sheet. Grid helpers `lib/orderSheetGrid.js`.
- Add stock from a vendor document (`docs/STOCK_DOCUMENT_IMPORT.md`, Inventory → Add from vendor document): reads a vendor's PDF / Excel /
  photo into a preview of stock items (code, name, category, picture, qty, landing cost, MRP = landing × catalogue markup), then
  creates the ticked ones and puts their quantities on the shelf (`POST /inventory/import-document/read|apply`, same reader and
  `_stock_item_from_po` as Receive goods; no PO). Not for goods already on a PO (use Receive goods). `StockDocumentDialog`.
- Stock in several places (`docs/STOCK_PLACES.md`): an item's `location` holds the rest and `places` [{location, qty}] the pieces kept elsewhere
  (`lifecycle.clean_places` / `trim_places` / `stock_places`; never more than `qty`, trimmed when stock falls in `_bump_item_qty`); the lookup floor
  filter, facets, Inventory filter and location analytics follow every place; a count for one place counts the pieces there and approval moves that
  piece with the total, `lc.move_piece`). `components/stock/PlacesEditor.jsx`.
- Stock categories (`docs/STOCK_CATEGORIES.md`): Inventory filters by division / status / category (with counts and "No category") /
  location; Inventory → Fix categories (admin) lists items with no category, a model name in its place, or a name that reads as
  another category, each with a suggestion in the company's own names (`backend/stock_categories.py`: `suggest`, `own_name`,
  `acceptable`), and applies the ticked ones, bringing the `inventory_categories` list in step
  (`GET /inventory/categories/review`, `POST /inventory/categories/apply`). `StockCategoriesDialog`.
  Adding one where stock is added ("Adding a category"): stock form and quick add use `components/stock/CategoryPicker.jsx`
  (`GET|POST /stock-categories`, per-division lists in settings `stock_categories.by_division`, `stock_categories.division_key`);
  stock add / edit grant adds; a save accepts the Master Data list + every division's list + the standard ones.
- Stock sweep (Dec 19): Inventory → Categories (`ManageCategoriesDialog`, `GET /stock-categories/manage`, `POST /stock-categories/rename|remove`:
  rename moves that division's items, onto an existing name merges, remove only when unused; `docs/STOCK_CATEGORIES.md` "Managing categories");
  stock items carry `colour` / `finish` (Colour and Finish filters, guessed from material / name for older items, `lib/stockLooks.js`,
  `docs/STOCK_COLOUR_FINISH.md`); several pictures before a new item is saved (`NewItemPictures`, `uploadExtraPictures`), Add photo on
  picture-less cards (`QuickPhoto`), sturdier phone photo reading (`shrinkPhoto`, `looksLikeImage`); sets over pieces billed a line each
  (Receive goods tick, vendor-document done screen, Inventory bulk "Make a set", `lib/setDraft.js`; `docs/PRODUCT_SETS_AND_SAMPLES.md`).
- Price tags (`docs/PRICE_TAGS.md`): Inventory → Print price tags prints the listed items on A4, six to a page (picture, Product Code =
  `sku` (our stock code), Model No = `model_no` when different, Product Type = `name`, Material = `material_finish`, Dimensions = free-text `dimensions` else the `*_mm` sizes,
  Price = `mrp`; `backend/price_tags.py`, `POST /inventory/price-tags.pdf`; never the cost). Receive goods and Add from vendor document
  take Material, Dimensions and a multiplier typed at loading: MRP = landing × multiplier, worked out on the server
  (`mrp_auto` + `markup`, `_mrp_from_landing`; a typed MRP is kept).
  Each tag carries a QR code (`price_tags.qr_text`: `<app>/scan/<sku>`, `link_base` from the browser, checked): any phone
  camera opens `/scan/:code` (`pages/ScanTag.jsx`, `lib/scanTarget.js`): sales → Store Walk `?add=<code>`, stock staff → the item
  page (`GET /inventory/by-code`), both → a choice kept per phone; Store Walk's scanner and Inventory's Scan button
  (`components/stock/CodeScanner.jsx`) read it too (`codeFromScan`, now in `lib/scanTarget.js`).
- Vendor Orders (`docs/VENDOR_ORDERS.md`, Stock → Vendor Orders, `manufacturer_orders`): D&W tracking-sheet columns, half billing
  (`billing_pct`, GST on the billed share; BT part / cash part), settlement (Unbilled / Unpaid / Partially / Fully Settled), Pay vendor
  oldest first (`POST /manufacturer-orders/vendor-payment`, preview first), sheet import (`vendor_order_import.py`,
  `/manufacturer-orders/import/preview|apply`, admin), record page `/manufacturer-orders/:id` (`…/{id}/context`). Role module
  `vendor-orders` (falls back to the Role's `inventory` row, `permissions.MODULE_FALLBACK`); Access button opens it for Accounts / D&W /
  managers (`/admin/role-access/vendor-orders`).
- Procurement (`docs/VENDOR_RFQ.md`, Stock → Procurement, `/procurement`): vendor quotation requests (`vendor_rfqs`, `backend/vendor_rfq.py`,
  "Vendor quotation requests" block of server.py). Ask several vendors (responses server-owned), record each quote (rate per line or a total,
  half billing), compare, and `POST /vendor-rfqs/{id}/award` turns only the chosen one into a vendor order (normal create, `rfq_id`); the
  others end Lost / Expired / Declined / No response. Lines copied from a quotation never carry prices; the WhatsApp text never the customer.
  Rides the `vendor-orders` grant; Vendor quotes card on the quotation and lead pages (`components/procurement/VendorQuotesCard.jsx`).
- Sold out (`docs/STOCK_SOLD_OUT.md`, `backend/stock_sold_out.py`): Inventory list rows / cards can be ticked (bulk bar: Mark sold out,
  price tags); "Not updated in N+ days" (`GET /inventory/not-updated`, last touched = created / updated / latest stock move). Mark sold out
  (`POST /inventory/sold-out[/preview]`, edit grant) posts an Adjustment −qty per item, sets qty 0 / status Sold, skips items held by an
  open order; `quantities` {id: pieces} marks only some pieces sold (the rest stay on sale; a held item's free pieces can go); batch kept in `stock_sold_out_runs`, `POST /inventory/sold-out/{run}/undo`. Stock coming back flips Sold → In Stock
  (`_bump_item_qty`). The Inventory list hides sold-out items (qty ≤ 0 or Sold, never `virtual`) unless "Show sold out" is ticked, the Sold status or Low stock is chosen (`isSoldOut`, STOCK_SOLD_OUT.md "Hidden from the stock list"; pickers unchanged). Item record page `/inventory/:id` (`pages/InventoryItemPage.jsx`, `GET /inventory/{id}/context`).
- MAP Materials (`docs/MATERIAL_STOCK.md`, Stock → MAP Materials, `/materials`, `pages/MapMaterials.jsx`): the accounts team loads a
  partner's invoice PDF (Heuristic Formulations, Tally; `POST /material-receipts/read` → checked → `POST /material-receipts`,
  `material_receipts` MR-YYMM-NNN, one per vendor invoice, PDF kept in Documents, undo while still on the shelf); lines → stock
  Receipts with `batch` / `unit_cost`, topped-up items at average landing cost. Use on a project = Issue with `project_use`
  (+ Return to bring back), at average cost; its net cost (`material_stock.used_cost`) is in project costing (`stock_material`),
  Deal P&L (`material_cost`) and the Project P&L report; the Company P&L counts an invoice loaded without a CRM PO as a purchase (`material_purchases`, before GST; a Tally payment naming it is `material_receipt_id`, not counted again). `po_reader` reads Tally PDFs with stray NUL bytes
  (`_scrub_pdf`), batch lines, CONT units, letterhead names. Rides `inventory` (use also with Projects edit).
- Studio kits (`docs/STUDIO_KITS.md`): a furniture package for one flat (`studio_kits`, `backend/studio_kits.py`,
  `/architect-studio/kits[/:id]`): slots (room, qty, optional, default product + up to 8 swap choices) from the Virtual Catalogue
  and stock, never stock holds (not a product set). Landing-price holders build / publish / version (Published = locked; New version
  = Draft copy, one draft per family; publishing retires the older one) and alone see cost + margin (gross, OC %, delivery %, net vs
  the admin's lowest margin `settings.studio_kits`, blank = not set) and the 5-7 lakh band check. Kit discount % or a kit price
  (turned into a %). Published kit -> DRAFT Furniture quote: one line per slot, `group` = room, line `discount_pct` = kit discount
  (none: `price_auto`), `kit_id`/`kit_version`/`kit_selection` on the quote, repeat-safe by `client_request_id`. Kit PDF never has cost.
  Flat combos (`backend/studio_combos.py`, `POST /studio/kits/from-template`): 2BHK / 3BHK templates filled from one supplier's
  collection (vendor_id) into a Draft kit in a 5-6 lakh band (selling price, never cost); gaps named not invented; `card.swaps` = each
  swap's price effect and band; the kit list carries price + band for people who see prices.
  Combos that build themselves: four `combo.auto` Draft kits (AUTO_PLANS) rebuilt from the preferred collection (admin choice, else
  vendor matching VE36/kraft = Living Concepts) plus all furniture; edited/published ones never touched (docs/STUDIO_KITS.md).
  Architect portal (`backend/studio_portal.py`, docs/STUDIO_PORTAL.md): `studio_partner_links` (stp_ token per architect, expiry,
  switch off) and `studio_client_links` (stc_, one kit for a client); public `/public/studio/...` and `/public/studio-client/...`
  replies are WHITELISTS of selling-price fields; a client's enquiry makes one lead with the architect as Reference.
  Combo board: `/architect-studio/kits/:id/board` (ComboBoard.jsx), picture-first Draft kit editor that saves as it goes; picture
  catalogue `GET /studio/kits/browse` (kind via scombos.classify, collection = vendor id or "stock", like/near/sort, no cost or
  supplier names); kit list `cover` thumbs. Tests: tests/test_studio_combo_board.py.
- Product sets + Sample Library (`docs/PRODUCT_SETS_AND_SAMPLES.md`): a set (`product_sets`, `backend/product_sets.py`, `/product-sets[/:id]`)
  is a kit of stock pieces (sofa 3+1+1 = 3-seater ×1 + 1-seater ×2), never stock itself; sets free = fewest whole sets the free pieces make;
  orders hold / invoices issue / credit notes return the pieces (`_expand_sets`, `_reserve_for_sale`); picker + stock-check + `_products_by_sku`
  know sets; pieces locked once an order carries it. Samples (`samples` + `sample_checkouts`, `backend/samples.py`, `/samples[/:id]`): record
  types fabric / leather / finish (MAP: size, finish, colour, substrate, approval for a lead / customer / project), copies, lend / Returned /
  Kept / Lost; Samples related list on lead / architect / project pages (`components/samples/sampleKit.jsx`). View + lend: Stock or Quotations
  view grant; add / edit / delete: Stock grant.
- Hybrid quotations + automatic vendor POs (`docs/HYBRID_FULFILMENT.md`, `backend/fulfilment.py`, "Hybrid fulfilment" block of server.py):
  quote / order lines carry `behavior` stocked_furniture | catalog_specification | custom_requisition (blank = default by line:
  stock code → stocked, D&W / MAP → spec, else custom); quote line `vendor_id` is a cost field. Order lines = `sales_order_items`
  (status, roll-up `sales.fulfilment_status`); confirmation / `POST /sales/{id}/generate-pos` raises one Draft PO per vendor via
  `fulfilment_outbox` (unique `open_key`, line `po_claim`, PO `auto_key`), PO lines carry `sales_order_item_id`; GRN takes
  `vendor_invoice_no` + `actual_unit_cost` (margin variance, `vendor_bills`); `vendor_payments` per PO; Tally kinds
  `purchase_bill` / `vendor_payment` (HSN / SAC apart). SQL-shaped contract `db/migrations/004_hybrid_fulfilment.sql`.
- One stock status list (`docs/INVENTORY_REVAMP_PLAN.md` "One status list"): `lifecycle.INVENTORY_STATUSES` (In Stock / Display /
  Sold / Missing / Reserved, `SELLABLE_STATUSES`) is the only list; older words fixed by Inventory → Fix statuses
  (`/inventory/statuses/review|apply|undo/{run}`, `stock_status_runs`, admin).
- Stock codes are unique per company: `INTEGRITY_INDEXES` rule `inventory.sku` (built once no duplicates; Data check lists them),
  `_raise_duplicate` names the item holding a code (`docs/INVENTORY_REVAMP_PLAN.md` "Unique stock codes").
- Quick add (`docs/STOCK_QUICK_ADD.md`, `components/stock/QuickAddItem.jsx`): Inventory → Quick add (Add Item on a phone) is a short
  photo-first form through the normal `POST /inventory`: name, division, category, MRP, qty, place; code shown before save; "Save & add
  another"; division / category / place remembered per phone (`madio.quickAdd`); same-name hint; never asks or sends `cost`.
- Stock sites and transfers (`docs/STOCK_SITES.md`, Stock → Stock Transfers `/stock-transfers`, `backend/stock_sites.py`): settings
  `stock_sites` (admin, one main site); item `site_stock` [{site_id, qty}] + server-owned `in_transit`, the main site holds the rest
  (`qty` stays the stock of record; `_bump_item_qty` trims other sites when qty falls); `stock_transfers` TR/YY-YY/NNNN Draft →
  Dispatched (in transit) → Received, each step a Transfer + Receipt pair on the ledger (`apply_qty=False`). Orders and goods received
  pick a site (STOCK_SITES.md "Orders and goods received"): `sales.site_id` (`PUT /sales/{id}/site`, context `stock_site`), invoices
  issue there (`_invoice_site`), returns go back where they left; PO receipt `site_id` → `receive_site_id`; a ledger line with
  `site_id` moves that site's split (`_move_site_stock`); reservations stay company-wide. Low stock / counts per site: not yet.
- Reorder levels (`docs/STOCK_REORDER.md`): items carry `reorder_level` / `reorder_qty` (None = not watched); low = on hand −
  order reservations ≤ level (`lc.low_stock`, `GET /inventory/low-stock`); Inventory "Low stock" filter + "Reorder N".
- Vendor invoice on a PO (`docs/PO_INVOICES.md`): `POST /purchase-orders/{id}/invoice` reads it (same reader) into a
  draft `po_invoices` compared line by line (`po_reader.compare_invoice`); attach applies only ticked rows through the
  PO's own PUT; kept in `vendor_invoices` + a Document (`entity_type=purchase_order`). `PoInvoiceDialog`.
- Landing cost (`docs/PURCHASE_RECEIPT.md` "Landing cost", `lifecycle.po_landing_units`): PO lines marked `is_charge`
  (transport, packing, loading … billed by the vendor; not stock) plus the PO's `extra_costs` are spread over the product
  lines by `cost_split` (value / qty / equal) into each new stock item's cost; none of it changes the PO's money. The vendor
  invoice dialog flags half-billed invoices (`po_reader.suggest_billing_pct`), marks charge rows and previews landing prices
  (`POST …/invoice/{inv}/preview`) before attaching (`docs/PO_INVOICES.md`).
- Purchase receipt (`docs/PURCHASE_RECEIPT.md`): half billing: PO `billing_pct` (form default 50, saved default
  100) → server-computed `cash_part`, `landing_total`, `payable_total` (cost-viewers only, `redact_purchase_order`);
  `lc.po_net` includes the cash part (P&L), `lc.po_payable` is the PO balance / approval amount. Vendor PDF row
  pictures → `po_pictures` + line `picture_id`/`thumb`. Receive goods (`/purchase-orders/{id}/receive-plan`, `/receive`
  with `item_id` or `new_item`) puts each line into an existing or new stock item (pictures, landing cost, MRP =
  landing × catalogue markup).
- PO sign-off: a PO above `lc.PO_APPROVAL_AMOUNT` (₹1,00,000) is `approval: "pending"` and can't be Issued until someone with the Stock
  approve grant presses Approve on the PO form (`po-signoff` banner → `POST /purchase-orders/{id}/approve`); a changed total asks again.
- Data check (`docs/DATA_CHECK.md`, Admin → Data check): `data_check.report` / `fix` tie leads and walk-ins to their
  customer (relations.backfill) and architect (reference text → leads `architect_id`, visitors `reference_id`,
  projects `architect_id`; unique matches only, empty links only); also run after every go-live load.
- Visitor type + footfall (`docs/FOOTFALL.md`): every walk-in has `visit_type` (regular / architect_referral / customer_referral
  (`referrer_customer_id`) / navaki / architect / with_architect; `backend/visit_types.py`, shaped by `server._shape_visit_type`,
  old rows derived by `type_of`); Analytics → Walk-ins & footfall counts everyone by type (`frontend/src/lib/visitTypes.js`).
- Navaki walk-ins: Analytics → Walk-ins (`analytics.walkins_summary`, tab `walkins`): visitor `referred_by`
  (set by the go-live load / Admin → Go-live Data → Tag Navaki walk-ins), Reference text, or phone on a Navaki lead.
- Attendance (`docs/ATTENDANCE.md`): `attendance_rules.py` (shift / late / half day / overtime, muster codes, leave
  balances, route summary); settings key `attendance`, `attendance_profiles` (per-person shift, work locations
  `site_ids`, `tracking`), `holidays`, `attendance_tracks` (opt-in route points, only while checked in; audited;
  purged with raw GPS). Leave = `/api/v1/leave` with `category` CL/SL/EL/LOP. Managers = admin / accountant / Role
  attendance approve. Muster Excel `/attendance/muster.xlsx`; `RouteTracker` in App.js.
- Guidance (`docs/GUIDANCE.md`): Start here (`/start`, `pages/StartHere.jsx`; sales logins land there once per sign-in) opens
  "Your first week" for the person's kind of work (`PATHS` + `guideRole` in `lib/guides.js`, chosen from grants, switchable),
  a Help button in every page header (`Topbar` → `HelpButton`), "Show me" walkthroughs on the real screen, tips on
  empty lists (`EmptyState` `tip`/`tour`). All wording and walkthrough targets (`data-testid`s) in `lib/guides.js`;
  engine `components/guide/GuideProvider.jsx`; progress `GET/PUT /me/guide` (`users.guide`).
- Work Scheduler (`docs/WORK_SCHEDULER.md`, `/work-schedule`): a day's tasks + meetings per person by hour; admin / Role
  tasks scope all = everyone, team = their team, else own day (`_schedule_people`); drag to move person/time, add at an
  hour, earlier open tasks; `GET/POST/PATCH /work-schedule[/tasks]`, `backend/work_schedule.py`, `pages/WorkScheduler.jsx`
  (rides the tasks grant). Week board (`GET /work-schedule/week`, `ws.build_week`), goods in/out lane
  (`_schedule_stock`); Daily Planner = the person's whole day (`GET /my-day`). Shared cards: `components/schedule/cards.jsx`.
  Tasks and Meet Planner are merging (step 1 of 2, `docs/WORK_SCHEDULER.md` "Tasks and Meet Planner are merging"): a
  task can carry `end_time`/`location`/`attendees` and is then a timed appointment, same as a meeting; an admin can
  move every meeting into Tasks from Meet Planner (`POST /meets/merge-into-tasks`, archived not deleted,
  `/meets/merge-into-tasks/undo` to reverse) — Meet Planner itself isn't retired until step 2.
- Promoters' meeting (`docs/PROMOTER_MEETINGS.md`, `/promoter-meetings`): weekly minutes, topics, decisions and
  action items; every promoter marked present agrees from their own login to one `version`, any change clears the
  agreements, all agreed = locked and each action item becomes a task (`ref_type` `promoter_meeting`). Promoters =
  admins + Partner analytics holders (`_is_promoter`, AuthContext `canAccess`), shared logins left out. Rules
  `backend/promoter_meetings.py`, routes `/promoter-meetings*` in server.py, `pages/PromoterMeetings.jsx` (reads again every 4 s).
- Stock reception and delivery (`docs/STOCK_FLOW.md`): `goods_receipts` (one per issued PO, Expected → Arrived →
  Checked → Received, `_sync_grn`, `pages/GoodsReceipts.jsx`) and delivery challans (`delivery_by`) are workflow
  entities `goods_receipt` / `delivery_challan`; starter rules `tenancy.DEFAULT_RULES` make a task per step (due from a
  record date: action `due_from`) that closes itself at the next step (`wf.STEP_TASK_ENTITIES`). Who handles stock:
  settings `stock_flow` (`receiver`, `delivery_person`). `backend/stock_flow.py`.
  Stock counts (`stock_counts`, entity `stock_count`, `backend/stock_counts.py`): Draft → Counted → Approved / Rejected;
  lines snapshot `system_qty` when counted; approval (inventory approve, not a counter; admin `self_approved`) posts
  counted − snapshot as Adjustments (`stock_count_id`); one open count per item; saves take turns (`_tenant_turn`).
  Tasks: counter on Draft, `approver` (setting `stock_flow.count_approver`) on Counted (`assign_to: "approver"`).
  Screen `pages/StockCounts.jsx` (`/stock-counts`, inventory grant).
- Walk-in → lead → quotation chain (`docs/VISITOR_TO_LEAD.md` "The chain"): Make lead needs walk-ins view + leads create;
  walk-ins list "Lead & quotations" column from `GET /visitor-links`; Log Visitor "Save & make lead"; sales Roles get walk-in
  edit once (`grant_sales_walkin_edit`).
- Walk-in → lead (`docs/VISITOR_TO_LEAD.md`): conversion carries every walk-in field (`backend/visitor_lead.py` `lead_fields`;
  joining an existing lead fills only its blanks, `blank_fills`); lead Reference = text + optional link `reference_type` /
  `reference_id` (architect / customer / staff / contact / partner) from `ReferencePicker` (`GET /leads/reference-options`,
  checked by `_shape_lead_reference`); Data check fills older leads from their walk-in (`data_check.visitor_fills`). Architects at the store (`docs/VISITOR_TO_LEAD.md`): a walk-in is a customer or an architect on their own
  (`visit_kind`, never a customer or a lead); a customer's walk-in can mark `architect_came`, carried to the lead.
- One customer, many leads (`docs/MULTIPLE_LEADS.md`): a lead is one enquiry; the chain below it is by `lead_id`. No phone
  block on leads: an OPEN lead on the same number sharing a division answers 409 `open_lead_exists` until sent with
  `confirm_new_lead` (`_alert_open_lead`, `_open_leads_by_phone`; screens `OpenLeadDialog`). Walk-in / call / WhatsApp
  conversions join only an open lead. Customer page "New lead" (`/leads?new=1&customer_id=`), lead page "Customer's other leads".
- Lead-to-Cash integrity (`docs/LEAD_TO_CASH.md`): partial unique indexes `server.INTEGRITY_INDEXES` (leads.visitor_id, sales.quote_id,
  invoices.tally_guid, payments.tally_row_key, quotes.primary_lead_id; `DuplicateKeyError` returns the winner; admin `GET /admin/integrity`
  lists duplicates). A quotation with an order is locked (money, lines, revise: 409); older versions' lines locked; line price edits logged
  (`price-change`). One primary quotation per lead (`is_primary`, `POST /quotes/{id}/make-primary`); pipelines count `lc.one_per_lead`.
  Tally receipts naming a CRM invoice link to it and its order or confirm the CRM receipt (`tally_confirmed_row_key`); credit notes go
  to Tally (outbox kind `credit_note`); outbox collect claims atomically.
- Go-live data model fixes (`docs/DATA_MODEL_FIXES.md`): Payments & Tax Invoices split receipts also write `payments`
  rows (`_split_to_ledger` → `_record_receipt`, `finance_payment_id`; older ones via Data check `/admin/finance-payments/ledger`);
  a vendor order costed through its committed PO counts once (`finance_lineage.counted_mos`); document numbers by
  `_claim_series_no` (`record_counters`) + unique indexes in `INTEGRITY_INDEXES`; owner ids beside owner names
  (`record_owners.py`, `_stamp_owner_id`), no two staff with one name, renames move records. Fixes 5–10: one primary
  quotation per lead+division (`primary_division`, `lc.deal_key`, `lc.closed_deals`); customer/project/D&W survey deletes
  guarded (`CUSTOMER_CHILDREN`, `PROJECT_CHILDREN`, Recycle Bin); survey→quote once, `opening_id` on quote/order/PO lines;
  FK indexes in `EXTRA_INDEXES`; `warranties` written on Completion (terms per division, tickets carry `warranty_id`);
  `api_canonical` mounted only with `CANONICAL_CRM_API=1`. Next phase: `docs/END_TO_END_DATA_MODEL.md`.
  Opportunities (next phase 1): one `opportunities` row per lead + division (`opportunities.py` `plan_lead`,
  `_sync_lead_opportunities` after every quotation / lead save; unique tenant+lead+`division_key`); quotes carry
  server-owned `opportunity_id`; `lc.one_per_lead(..., opportunities)` feeds the sales dashboard and Sales Tracker;
  `GET /opportunities[/{id}]` (quotes grant), admin `GET|POST /admin/opportunities/backfill` (dry run / backfill); lead page `OpportunitiesCard`.
  Deals board `/deals` (`pages/Deals.jsx`, `docs/DEALS_BOARD.md`): one card per opportunity; `POST /opportunities/{id}/stage` saves the
  primary quotation through `_QUOTE_CRUD["update"]` (all quotation rules), `POST /opportunities/{id}/primary` runs Make primary. Old board is "Quotation board".
  Payment allocations (next phase 2): `payment_allocations` place each receipt on invoices (`allocations.py`; default =
  on its order, else its invoice; split via `allocations` on `POST /payments` or `PUT /payments/{id}/allocations`);
  invoice paid = placed + the order's unplaced money oldest first; admin `GET|POST /admin/payment-allocations/backfill`.
  Assets (next phase 3): `assets` (`assets.py`), one per installed order-line unit (MAP: one per area), written when
  Installation / Application is ticked (`_write_project_assets`), stamped with the warranty; tickets carry `asset_id`
  (`AssetPicker`); `GET /projects/{id}/assets` (`AssetsCard`), admin `GET|POST /admin/assets/backfill`.
  Site visits (next phase 4): `site_visits` (`site_visits.py`, VIS-YYMM-NNN, type survey|measurement|install|application|
  snag|service, crew user ids, Planned → In progress → Done / Cancelled) + `measurements`; surveys carry `visit_id`;
  Service → Site visits `/service/visits` (`pages/SiteVisits.jsx`), project `SiteVisitsCard`, ticket
  `POST /service-tickets/{id}/visits`; admin `GET|POST /admin/site-visits/backfill` (+ `/undo` by run id).
  Visit dates (logged later): a walk-in's `date` is editable on Log Visitor ("Visit date", not after today, `_shape_visit_date`;
  `created_at` never changes); a Done site visit's `visited_on` (picked on check-out, editable, `sv.visit_day` lists / sorts by it).
  See docs/VISITOR_TO_LEAD.md "Visit date", docs/DATA_MODEL_FIXES.md "Site visits".
  Finish selections (next phase 5): `finish_selections` (`finishes.py`) for Madio Architectural Plasters projects,
  Proposed → Approved / Rejected; Sample Approval needs one Approved; quote / order lines carry `finish_selection_id`
  and conversion refuses unapproved finishes (`_check_finishes_for_order`, setting `finish_selection.required`);
  project `FinishSelectionsCard`; admin `GET|POST /admin/finish-selections/backfill` (from finish samples).
  Timeline events (next phase 7): `timeline_events` (`timeline.py`) store each lead / quotation / project timeline item
  (unique tenant+entity+entity_id+source_key); `_sync_timeline` writes them (note route, calls / tasks after-write, on
  open, admin `GET|POST /admin/timeline-events/backfill`); `GET /activity/{entity}/{id}` reads them with the same grants.
  Schema validators (next phase 8): `validators.py` `RULES` → `$jsonSchema` (moderate, error) on 12 collections, put on at
  start-up by `ensure_validators` only where no stored row fails (`failing_filter`), else held back and listed on Data check
  (`GET /admin/validators`, `POST /admin/validators/check`). A new field rule there needs every writer to set it.
  Vendor orders in purchase_orders (next phase 6, `po_store.py`): rows with `type: "vendor_order"` (id kept, alias
  `manufacturer_order_id`); `server.db` is `po_store.merged(...)`, so `db.manufacturer_orders` = those rows and
  `db.purchase_orders` = POs only (a query naming `type` sees both). Start-up `po_store.migrate` copies the old
  collection (originals kept; again after 15 min); admin `GET|POST /admin/vendor-orders/merge`, `/merge/copy-back` (rollback).
  Tests: conftest makes every mock database merged; `db.raw` is the plain one.
- Every quotation belongs to a lead (`docs/QUOTE_LEADS.md`, Salesforce Quote → Opportunity): a quotation saved without `lead_id` joins its
  project's lead or the customer's open lead in its division, else one is made from it (`_quote_parent_lead` in `_link` on create,
  `quote_lead.py`; origin `quotation`); older ones by the admin run Data check → Quotations with no lead (`/admin/quote-leads`, undo, `quote_lead_runs`).
- Walk-ins wanting several divisions (`docs/VISITOR_DIVISIONS.md`): visitors and leads carry `divisions` (all wanted,
  in order) + `division` (= the first, main), kept together by `_shape_divisions`; `DivisionPicker` on both forms;
  conversion makes one lead with all of them (an existing lead gains new ones); filters/analytics match any of them.
- Why deals are lost (`docs/LOST_REASONS.md`): moving a lead or quotation into a lost stage (terminal, not won) needs
  `lost_reason` from the Master Data list `lost_reasons` (+ `lost_note`; server stamps `lost_at`/`lost_by`;
  `_lost_reason_gate` in `validate_stage`; creation and old records never asked; reopening clears it). UI:
  `LostReasonDialog` (`useWhyLost`, retries the save with the reason). Analytics → Leads and Sales Tracker `lost_reasons`.
- Going cold (`docs/FOLLOWUPS.md`): `GET /followups/going-cold` (`operations.going_cold`, `record_activity`): open
  leads/quotes without meaningful activity (timeline entry, stage change, `revised_at`, Call Log, ticked linked task;
  never `updated_at`) for 3 / 7 / 14 days (needs attention / going cold / at risk, `settings` key `going_cold`); a
  lead and its open quotes are one deal; booked or lapsed ones only on request; suggested next step; totals by step,
  owner, division (money once); 90-day lost reasons apart. Follow-ups tab `GoingColdPanel`, Daily Planner `going_cold`.
- Access model (`docs/ROLE_ACCESS.md` "How access is decided"): account type (admin / accountant / user) → Role (one each,
  Salesforce profile) → permission sets (`roles.kind = "permission_set"`, `users.permission_set_ids`, only add) → special access
  (`permissions.SPECIAL_ACCESS` on Roles / sets: view_cost, view_supplier_names, view_project_money, run_payroll, manage_attendance, convert_quotes (Convert to sale; given to the "Sales Manager" Role once at start-up);
  read via `perm.has_special(user, key)`, the signed-in user carries `special_access`). One module list: `frontend/src/lib/access.js`
  = `server.ROLE_MODULES`. Setup strip `AccessTabs` (Users · Roles & permission sets · Teams). A permission set is never anyone's Role.
- UI baseline (`docs/UI_BASELINE.md`): Salesforce Lightning layout on every device. Phone = card lists (`lib/responsiveTables.js`; `data-no-stack` opts out),
  bottom menu, bottom-sheet forms, floating "New"; touch sizes by `pointer: coarse`; dates via `fmtDate`; page headers via `Topbar`, records via `RecordPage`.
- Role ticks are honoured (`docs/ROLE_ACCESS.md` "Role ticks the server honours"): quotes approve = discount approval (never your own quote),
  projects delete = delete a project; screens hide write buttons via `canDo(module, action)` using the same module as the server guard.
- Sales access (`docs/ROLE_ACCESS.md`): the sales Roles (Sales Executive / Associate / Manager / Salesperson / Sales Manager) can be opened so the
  sales team sees everyone's sales records plus Stock (view), Catalogues and the WhatsApp Inbox: Roles & Permissions → Open up sales access
  (`backend/role_access.py`, admin routes `/admin/role-access/sales[/apply]`); only widens, never delete/approve/export, tasks stay personal. New
  Roles from the staff import start open. People and access on the same screen (`access_review.py`, `components/AccessPanel.jsx`): give a Role to several people
  (`POST /admin/access/assign`), per-person access check (`GET /admin/access/review`), backups of Roles + people's access (`access_backups`,
  `/admin/access/backups[/{id}/file|restore]`; never secrets, never account type). "Own" scope needs the owner name to equal the login name exactly, "team" needs a `team_id`.
- Staff import (`docs/STAFF_IMPORT.md`, Admin → Staff import): reads the Employee Data sheet (helpers never imported;
  the main table and the ID-number list are joined by name + designation + ID month), previews, then saves
  `users.employee` (employee ID, designation, birth / joining dates, blood group), makes the Role for each designation
  if the company has none (`staff_import.ROLE_FOR`; an existing Role is never rewritten) and gives it, and makes
  logins with a one-time temporary password. A current Role changes only where ticked. `backend/staff_import.py`.
- List order (`docs/LIST_ORDER.md`): every list is sent date newest-first then by document number (`lifecycle.LIST_ORDER`,
  `list_order(collection)`: used by `make_crud` and the custom list routes; code / name order where a list has no date);
  the main list headings sort on click (`SortTh`, `useTableSort`). Add a new list's order to `LIST_ORDER`.
- Performance (`docs/PERFORMANCE.md`): production's API is on Render's **free plan, in Oregon** (sleeps when idle, 0.15 CPU) — the main
  cause of "slow"; the owner's fixes are in that doc. In code, `tenant_cache.py` remembers a company's Roles and hide rules for 10 s
  (`TENANT_CACHE_SECONDS`, 0 = off; dropped by `_roles_changed` / `_save_fy_settings`; never the user's own record), and
  independent reads in one request should run together (`asyncio.gather`, as `/my-day` does). A write to Roles or the `fy` settings must
  drop the cache. A `make_crud` list past `LIST_LIMIT` (3,000) is cut and marked `X-List-Truncated` / `X-List-Limit`
  (`backend/list_cap.py`); `lib/listCap.js` + `components/ListCapBanner.jsx` (in `Layout`) say so on the page
  (PERFORMANCE.md "Lists that stop short"). A custom list route can use `list_cap.read`.
  The app shell loads through one call, `GET /bootstrap` (profile, company, Roles, business profile, guide, linked accounts;
  `lib/bootstrap.js`, shared by `AuthContext`, `TenantConfigContext`, `GuideProvider`, `OrgSwitcher`, each with its own call as fallback).
  Memory (512 MB server): pictures decode at a reduced scale (`pictures._open(raw, target)`) and go through `server._prepare_picture`
  (one at a time, `malloc_trim` after); start-up sets `M_ARENA_MAX=2` and a one-minute `malloc_trim`. New picture paths use `_prepare_picture`. Pictures never go into the activity trail (`_slim_for_log`, read with `ACTIVITY_LEAN`); stock reads that don't show pictures project them out (`NO_PICTURES`).
- Looks (`docs/THEMES.md`): six looks (Pebble default, Pebble Night, Classic, Heritage, Midnight, Sage) in `src/skins.css`
  (`html[data-skin]`), chosen by `lib/skin.js`: the person's `ui_prefs.skin` (account menu `SkinSwitch`, `PUT /me/preferences`)
  → company `business_profiles.ui_skin` (admin, Business Settings `CompanySkinSettings`, `PUT /settings/ui-skin`) → Pebble.
  Dark looks remap fixed Tailwind greys / tints; new fixed colours should use the tokens.
- Team status: heartbeat (`POST /presence/heartbeat`), `GET /presence`, `PUT /presence/me` (`backend/presence.py`,
  `presence` collection); header Team panel with quick chat (`components/team/TeamPanel.jsx`, `lib/presence.jsx`).

- CI/CD (`docs/CI_CD.md`): "backend tests" on every push; `deploy-staging.yml` (`preview` →
  staging.madio.in + `madio-crm-api-staging`) and `deploy-production.yml` (`main` → crm.madio.in +
  `madio-crm-api`) share `deploy.yml`: Render deploy hook at the tested commit, Cloudflare Pages Direct Upload
  (one project per target, `wrangler.toml` generated with `BACKEND_URL`), post-deploy checks
  (`backend/tools/render_deploy.py`, `post_deploy_check.py`). Never commit `frontend/wrangler.toml`.

## Core rules (never break)
- Every document carries `tenant_id` (the company/tenant) and `division`.
  The codebase uses `tenant_id`, not `company_id`. Don't introduce a second name.
- Every query is tenant-scoped. In the backend, go through the single
  chokepoint `tenancy.scope(query, collection, user)` for reads and
  `tenancy.stamp(doc, collection, user)` for writes. New tenant data
  collections must be added to `TENANT_COLLECTIONS`.
- The tenant comes from the authenticated user record, never from a header or
  client-editable claim. Fail closed: no tenant means match nothing.
- No cross-tenant reads, ever.
- One codebase. Divisions and tenants are configuration, not forks.
- Quotation is ONE engine with per-division templates (`quotation_templates.py`);
  only the formats differ. Division presets (`division_preset(tenant, division, settings)`:
  layout, mm/ft lines, rounding, GST, standard terms, highlights, bank, logo in
  `backend/assets/brand/<tenant>/`) drive the workspace and the branded PDF
  (`backend/quote_pdf.py`, `GET /quotes/{id}/pdf`). Quote Builder's starting sheet offers one card per
  division (Furniture, MAP, D&W; no industry templates, no Blank Quote) that makes the quotation and opens the
  workspace (docs/QUOTATIONS.md "Quote Builder starts a division quotation"). Older Quote Builder quotes
  (sections, no lines) print in the same branded format (`layout="builder"`);
  workspace lines carry `group` (printed with subtotals) and `image_url`
  (typology / product picture). Money rules per division/company:
  `tax_transport` (D&W: GST on transport too), `gst_extra` (MAP: printed
  total before GST; stored `grand_total` still includes it), a quotation's own
  `tax_pct` (any rate 0–28, `_quote_gst_rate`; the standard GST term is restated at
  it, `retarget_gst_terms`), `discount_pct`,
  `markup` (D&W rate = line `cost_rate` × 1.6; `cost_rate` is a landing price,
  redacted for non-cost staff, never on the sale), `validity_days`,
  `payment_plans`, `quote_fields` (aluminium rate term). The workspace shows each
  division's own line columns (`preset.layout`: catalogue / finish / openings). A line's
  own `discount_pct` keeps the list price in `mrp` and the discounted one in `rate`
  (server-side); past the company's `line_discount_limit` (Master Data → Quotations, 45)
  it needs the same admin sign-off as the 10% rule (`_quote_approval`). A deal closed at a round figure: `deal_price` + `deal_price_basis` incl/excl GST (save-total, workspace
  Discount → Deal), the discount worked back by `lc.quote_total(deal_price=)`, printed as "Less : Special Discount (deal price)"
  (`docs/QUOTATIONS.md` "Deal price"). Stored quote totals
  follow the lines (`_refresh_quote_totals`). Preview / Export (`PdfPreviewModal`, PDF.js) shows the
  quotation, then downloads the PDF or an Excel workbook (`GET /quotes/{id}/xlsx`, `quote_xlsx.py`, same data
  and `quote_pdf.totals_rows` as the PDF). Typologies + markup live in
  Master Data → Quotations (`/quote-settings`); MADIO's D&W typology library
  is 84 designs (`T-01`…`T-84`, `server.QUOTE_TYPOLOGY_DEFAULTS`, diagrams
  from `backend/tools/gen_typologies.py`), each with an optional `category`
  that narrows the Quote Workspace's typology picker — `GET
  /quote-settings/typology-library-defaults` lets an admin preview and load
  a newer library without it silently changing what's already saved. See
  `docs/QUOTATIONS.md`.
- Don't rename or restructure modules outside the task's scope.
- Access control (release hardening, `docs/GOLIVE_SPRINT_STATUS.md`): a non-admin needs a valid Role
  (`permissions.py`; no Role = no module access; `ALLOW_ROLELESS_ACCOUNTS=1` is the temporary bridge, see
  `docs/ROLE_MIGRATION.md`). Tests run with the bridge on via `tests/conftest.py` unless a module sets
  `STRICT_ROLES = True`. Projects: cost, margin, incentive and petty-cash budget only for
  `_may_see_project_financials`; own/team scope = projects the person takes part in plus unassigned ones
  (`_projects_scoped`). Leads: own/team scope also covers unassigned leads (the team's pool,
  `UNASSIGNED_IN_SCOPE` in `_scope_owners`), so imported leads and shared division logins (MF, MAP) see them.
  A Role can be limited to one or several divisions (`roles.divisions`, empty = all; `docs/ROLE_DIVISIONS.md`):
  visitors, leads, quotations and sales orders outside them read as not found and can't be made; a person with `users.all_divisions` ("Works in every division", default for new staff; everyone ticked once by run `all-divisions-1`, undo `POST /admin/all-divisions/undo`) is never limited and is in every team (`_team_member_names` = everyone)
  (`perm.divisions_for`, `_division_clause` / `_division_ok` / `_require_division`, `DIVISION_LIMITED`); records
  with no division stay open to all; other modules and analytics are not limited by it. Quote conversion takes turns per company (`_ORDER_LOCKS`). Backups: `tools/db_backup.py`,
  `tools/restore_drill.py`, `docs/BACKUP_RESTORE.md`. Never commit a secret, a backup, or business data.

## End-to-end flow (the spine)
Visitor → Lead → Quotation → Sales Order → Vendor PO → Vendor Delivery
→ Project Execution/Installation → Customer Payment Closed

## Supporting modules
Finance (customer receipts, vendor payments, ledger), Attendance.

## Vendor module (critical)
- Vendor partners master (per division), collection `vendors`
- Vendor PO linked to a Sales Order (one SO can have multiple POs), collection
  `purchase_orders` (vendor orders are stored there too, `type: "vendor_order"`, `po_store.py`)
- PO status: Raised → Confirmed → In Production → Dispatched → Delivered → Installed
  (vendor orders are `manufacturer_orders`: Quoted → … → Installed, with
  `promised_date` / `delivered_date`, stamped on first Delivered)
- Vendor payments against a PO: amount, date, mode, reference
- Per PO: value, paid, balance, promised vs actual delivery date
- Per SO: sale value − total PO cost = gross margin

## Dates
Business dates are IST: the server sets `TZ=Asia/Kolkata` at import
(`date.today()`), the frontend uses `todayIST()` / `isoDateIST()` from
`lib/format.js` — never `new Date().toISOString().slice(0, 10)` (UTC: it gives
yesterday until 05:30 IST). Timestamps stay UTC (`now_iso`).

## Working rules for Claude Code
- One task per session. Plan first, then implement, then test, then commit.
- Small commits with clear messages.
- If a change touches more than one module, stop and list the impact before editing.
- Backend tests: `python -m pytest tests -q` from `backend/` (Mongo is faked
  with `mongomock_motor`; install it alongside `requirements.txt`).
- Frontend check: `CI=true npm run build` from `frontend/`.
