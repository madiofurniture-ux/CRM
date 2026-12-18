# Quotations: one engine, three division formats

A quotation is priced from its lines in the workspace (`/quotes/ws/:id`). It
prints in its division's branded format (`GET /quotes/{id}/pdf`). The engine
is one (`lifecycle.calc_line`, `lifecycle.quote_total`). What differs by
division is the preset in `backend/quotation_templates.py`
(`division_preset(tenant, division, settings)`): generic format rules, plus
the company's own money rules (MADIO's in `COMPANY_PRESETS["madio"]`).

The formats follow MADIO's own quotations:

| | Doors & Windows | Furniture | MAP |
|---|---|---|---|
| Sample | Sai Silks / Kalamandir, AF-2610-182 /1 | Sohini Builders, AF-2602-100 | Gammadion Studios, AF-2610-178 |
| Lines | Typology (diagram), specification, W×H mm, sft = W×H/90,000, qty, total sft | Picture, model number, colour, description, unit price × qty | Picture, finish + colour code, description, rate per sft × area |
| Rate | MFG ₹/sft × markup (1.6), or typed | typed / stock price breaks | typed |
| Discount | "Less : Discount (10%)", then Taxable Value | "After Discount" | — |
| Transport | Transport / Handling, **GST charged on it** | H&T, untaxed | H & T Charges |
| GST | GST @ 18% on taxable value + transport | GST 18% on the value after discount | "GST (18%) Extra" — not in the printed total |
| GST rate | 18% unless changed on the quotation (see "GST rate on a quotation") | same | same |
| Closing line | NET AMOUNT PAYABLE (rounded to ₹100) | TOTAL | GRAND TOTAL (before GST) |
| Validity | 3 days (aluminium prices) | 7 days | 30 days (CRM default) |
| Standard terms | 14, as on AF-2610-194 (Nov 2026), plus the aluminium rate | 16, as on AF-2610-181 (Oct 2026): payment & pricing, customised orders, delivery / installation / warranty | 6, as on AF-2610-178 |
| Payment schedule | > ₹1,00,000: 70% with PO, 20% before dispatch, 10% after delivery; else 100% advance | > ₹1,00,000: 90% with PO, 10% before delivery; else 100% before dispatch | 100% before delivery |
| Extras | Project summary, executive highlights ("integrates {glass} as requested" from the lines' glass), aluminium 6063 rate term | Bank details | Area includes wastage (wastage % per line) |

## Calculations (`lifecycle.py`)

- `calc_line`:
  - D&W lines (`dim_unit = "mm"`): the **exact** area W×H/90,000 × qty is billed (as the template's `Sft = W×H/SftDivisor`); `sft_each` and `sft` are that rounded to 2 decimals for display.
  - Feet lines: `sft = W×H×qty`. With `wastage_pct`, billed sft is the measured sft plus that %; `sft_measured` keeps the measurement.
  - `amount = (sft or qty) × rate`. A MAP line typed as area only uses qty as the area.
- `quote_total(subtotal, discount, tax_pct, transport, round_to, tax_transport=, discount_pct=, round_mode=)`:
  - `round_mode` "down" (Doors & Windows, preset `round_mode`) rounds the net payable **down** to `round_to`, as the template's `ROUNDDOWN(total, -2)`; every other division rounds to the nearest.
  - `discount_pct` (when set) makes the discount that % of the subtotal, so it follows the lines.
  - With `tax_transport`, GST is charged on taxable value + transport.
  - Returns `before_tax` (taxable + transport): the total MAP prints with "GST extra".
  - The stored `grand_total` always includes GST. That is the order value, so the sale, invoice and P&L see what the customer pays.
  - MAP's printed "GST (18%) Extra" row carries no rupee amount, so its `terms` (`quotation_templates.py`) say in words
    that the amount above is before GST — without it, a customer reading the PDF's bottom-line box has nothing telling
    them 18% more is coming. D&W's terms already said this explicitly ("18% GST will be applied on all applicable
    charges"); MAP's didn't, until this line was added.
- `markup_rate(cost_rate, markup)` and `line_cost(line, unit_cost)` give the D&W rate and the margin figures.
- `payment_schedule(total, plans)` picks the plan whose "above" threshold the total passes. Stages round to rupees and the last stage takes the remainder.

## GST rate on a quotation (2026-11-10)

A quotation starts at its division's rate (18% at MADIO) and the rate can be changed on it:

- **Any rate from 0 to 28** can be chosen: the usual slabs (0, 5, 12, 18, 28) or "Other %" typed to 2 decimals.
  A part-billed order is quoted at an effective rate (18% on half the value is 9%, as on MADIO Furniture's
  AF-2610-181), which the slabs alone could not express. `_quote_gst_rate` refuses anything else with a 400.
- **Where:** the workspace totals bar and the New Quotation form (`components/GstRateInput.jsx`; on a new
  quotation "Division's rate" sends nothing, so the division's own rate applies). `POST /quotes/{id}/save-total`
  and the quotation save both take `tax_pct`.
- **The printed GST term follows the rate.** A division's standard term that names the rate is its preset's
  `gst_term` ("GST @ {gst}% will be applied on all applicable charges." for D&W, "GST ({gst}%) is extra…" for MAP;
  Furniture's terms name no rate). `division_preset` fills `{gst}` with the division's rate, a new quotation's
  terms are written at its own rate, and when the rate changes `quotation_templates.retarget_gst_terms` rewrites
  that one term in place (also the wording used before this change, `gst_term_legacy`). A term someone worded
  themselves is never touched. The PDF's GST row already printed the quotation's rate.

## Compact line editor (2026-11-21)

The workspace's lines work like Salesforce's quote line editor (`pages/QuoteWorkspace.jsx`):

- **Phone:** each line is one compact row (picture, name, code + stock, "qty × unit price · −disc%", amount).
  Tapping a row opens it for editing (description, prices, the "Under the line" details below, Remove / Done);
  only one line is open at a time, and a new blank line opens by itself.
- **Tablet / desktop:** the table rows stay; the "Under the line" details sit behind each row's details button
  (sliders icon) or its picture, instead of an always-open row under every line.
- **Quick add:** product search is the first, full-width control; Pictures and Add line beside it; the group new
  lines go into ("Add to") on the row below.
- **Totals pinned:** a bar at the bottom of the screen shows items, subtotal, GST and the payable total while the
  lines are scrolled; it steps aside when the full totals panel is in view, and its Totals button jumps there.
- **Cost & margin:** stock lines' landing price / margin and the Margin card show only after the "Cost & margin"
  button is pressed (remembered per browser, `localStorage` `quote.showCost`), so they aren't on screen in front
  of a customer. The server still sends cost only to cost viewers; the D&W MFG column is an input and stays.

## Each division's own line table (2026-11-10)

The Quote Workspace shows the columns a division's quotation prints, not one table for all
(`preset.layout`, `pages/QuoteWorkspace.jsx`):

| Division (layout) | Columns | Under the line |
|---|---|---|
| Furniture, Kitchens, Wardrobes (`catalogue`) | Description, Model no., the preset's column field (Colour / Finish), Unit price, Disc %, Qty, After discount | Picture, other specification fields, group |
| MAP (`finish`) | Description, Finish, Colour code, Rate / sft, Area (sft), Amount | Measured W × H ft and number of walls, wastage %, picture, group |
| Doors & Windows (`openings`) | Description, W mm, H mm, Sft, Qty, Total sft, MFG / sft, Rate / sft, Amount | Typology, specification, own picture, group |

- **MAP area:** typed straight into Area (it is the line's quantity), or measured under the line. Once W and H
  are both filled the Area cell shows the computed area, and the quantity becomes the number of such walls
  (starting to measure a line whose quantity was a typed area resets it to one wall).
- **Doors & Windows** prints its specification as on its own quotation: "Section" and "Finish" (the screen's
  "Section Company" and "Color Type"; `print` on the spec field).
- On a phone the line cards carry the same fields.

## A line's own discount (2026-11-10)

MADIO Furniture's quotation gives every line a unit price, a discount and "After Discount" (AF-2610-181:
30–45% off). A quote line now carries `discount_pct`:

- **How it is stored:** the unit (list) price in `mrp`, the discounted price in `rate`
  (`lc.discounted_rate`, worked out on the server in `normalize_quote_line`, never trusted from the screen).
  A line with no list price yet takes the rate it had as one; removing the discount puts the rate back at
  the list price. So a line's `amount`, the quotation's `subtotal` and everything made from it (order,
  invoice, P&L) are already after the discount: nothing downstream changed.
- **What prints:** when any line has a discount the catalogue PDF adds the columns Unit Price, Qty, Amount
  (at the list price) and After Discount ("(30% off)"), and the totals read Sub Total (at list prices) then
  After Discount. Without one it prints as before.
- **Workspace:** `discounts` in `GET /quotes/{id}/workspace` gives `list_total`, `saved`, the company's `limit`,
  the lines `over` it and whether the whole-quotation rule applies (`by_total`).
- **Sign-off:** a line discounted by more than the company's limit needs an admin's approval, the same
  approval the 10% rule on the whole quotation uses (`_quote_approval`). The limit is
  `line_discount_limit` in Master Data → Quotations (`PUT /quote-settings`, admin; 45 until a company sets its
  own). A sign-off stands while every over-limit line is at the % signed or less (`line_discount_sig`,
  `lc.discounts_covered`): lowering one keeps it, raising one or discounting another line asks again, and so
  does any change after a rejection.
- The Quotations form keeps a line's discount when it saves the line again; form lines sent with
  `discount_pct` are stored the same way.

## Preview, then export as PDF or Excel (2026-11-10)

The workspace's **Preview / Export** button (and the Quote Builder's Preview) opens the quotation as it will
print, with **Download PDF** and **Download Excel** in the same window (`components/PdfPreviewModal.jsx`).

- **Preview:** the PDF from `GET /quotes/{id}/pdf`, drawn page by page with the self-hosted PDF.js
  (`lib/pdfjs.js`), so it also shows on a phone, where a browser will not display a PDF inside a page. If
  PDF.js cannot load, the browser's own viewer is used. Nothing is saved until a download is pressed.
- **Excel:** `GET /quotes/{id}/xlsx` (`backend/quote_xlsx.py`) builds a workbook from exactly the data the PDF
  is built from (`_quote_document(quote_id, user, render)`): who it is for, the division's own line table,
  totals, project summary, payment schedule, highlights, terms, bank details. Amounts are numbers, pictures a
  line carries are placed in the sheet, the heading row repeats when printed, and wide tables print landscape.
  The rows between the table and the amount payable come from `quote_pdf.totals_rows`, shared by both, so the
  PDF and the workbook cannot disagree.
- **Access** is the PDF's: the quotes grant, own / team scope and the Role's divisions (`_quote_or_404`). The
  manufacturer's rate and landing prices are in neither file.
- The PDF is the copy for the customer (logo, layout). The workbook is for the team's own working; it carries
  no logo.

## MAP lines are "available options"; save the quotation as an attachment (2026-11-16)

- **MAP (finish layout):** a line picked from the catalogue is one of the plaster / finish options on offer, not
  stock, so the workspace shows a neutral "Available option" chip (`StockSplit option`) instead of "Not in stock · N to
  order". The stock check itself and the other divisions are unchanged.
- **Save to attachments:** the Preview / Export window (`PdfPreviewModal`, from the workspace and Quote Builder) has
  "Save to attachments". It stores the PDF shown as a Document on the quotation (category Quotation, named
  `Quotation <no> <date>.pdf`, so each save is its own copy) through the normal `POST /documents`; needs the
  `documents` create grant. The Attachments tab refreshes.

## MAP: GST shown in rupees, total includes it; Excel carries the logo (2026-11-17)

- MAP's totals now read Sub Total → Less : Discount → Taxable Value → H & T Charges → **Total Before GST** →
  **GST (18%)** in rupees (on the value + H & T, `tax_transport`) → **GRAND TOTAL (INCL. GST)**, the same figure as the
  order value and the payment schedule. It used to print "GST (18%) Extra" with no amount and a grand total without it, so
  the PDF and Excel disagreed with the schedule beneath them. A few paise of rounding are not printed as a row.
- The standard GST term for MAP now reads "GST (18%) is shown above and included in the grand total." (the earlier
  wording is `gst_term_legacy`, so a rate change restates it; `quote_pdf.print_terms` prints the earlier wording of an
  older quotation in the new words so it never contradicts the totals).
- The Excel workbook has the division logo at the top (row 1, the file the PDF prints), as the PDF has.

## A quotation with no terms saved prints the standard terms (2026-11-18)

Quotations loaded from MADIO's AF sheet at go-live were saved with no terms (`terms: []`; the sheet's remarks are
follow-up notes, not terms), so once lines were added their PDF and Excel had no Terms & Conditions at all
(AF-2610-183). A quotation with nothing saved now prints its division's standard terms, with the GST term restated at
the quotation's own rate (`_branded_quote_pdf`). Saved terms, even a single one, are printed as they are. Editing such a
quotation's terms still starts from an empty list; nothing is written to the record by printing it.

## One page where it can (2026-11-17)

A quotation whose last block (often just the signatures) spilled onto a second page is laid out again with tighter
gaps between blocks, smaller table padding and slimmer top / bottom margins (`quote_pdf.render`: tries 0.75, 0.55 and
0.4 of the normal spacing) and the first layout that needs fewer pages is kept. A short quotation is untouched and a
long one still runs over, with its table heading and totals as before. Text size is never reduced.

## A quotation says who it is for (2026-11-24)

Quote Builder used to create the quotation the moment "Blank Quote" or a template was clicked, named
"New Customer", before anyone was chosen; leaving the screen (or pressing "Load Industry Template" again) left
that placeholder in the quotations list (e.g. AF-2611-233). The starting-point dialog now asks "Who is it for?"
first (`CustomerProjectPicker`, or a name only, `NameOnlyCustomer`) and only then makes the quotation; loading a
template from an open quotation starts the new one for the same customer. The server refuses a new quotation with
no customer, project or lead and a blank or "New Customer" name (`_placeholder_customer` in
`normalize_quote_template`, 400). Editing an older placeholder quotation is still allowed.

## Quote Builder starts a division quotation (2026-12-15)

jags (2026-12-15): "hide interior template from there. Need furniture, MaP and Doors&Windows quotation options only."
The Quote Builder's "Choose a Starting Point" sheet used to offer three industry templates from
`quotation_templates.TEMPLATES` (Interior & Modular Joinery, Architectural Doors & Glazing, Surface Coatings &
Texture Paint) and a Blank Quote, each opening the drag-and-drop canvas with sample rooms and generic columns. It now
offers one card per division the person may quote in (the company's division roster, narrowed by their Role's
divisions, as on the Quotations page): **Furniture Quotation**, **MAP Quotation** (Madio Architectural Plasters) and
**Doors & Windows Quotation** at MADIO. "Who is it for?" is still asked first. A card makes the quotation in that
division (`POST /quotes` with `division`; its logo, layout, terms, GST and validity come from the division preset)
and opens it in the Quote Workspace (`/quotes/ws/:id`), the same screen Leads, Store Walk and New Quotation open.

Blank Quote was dropped: a blank canvas had no division, so it printed on Furniture's default, and each division card
already starts an empty quotation in the right format. The header button "Load Industry Template" is now
"New Quotation" and opens the same sheet for the open quotation's customer. Quotations made earlier from a template
(they carry `sections`) still open in the canvas (`quoteEditPath`), and the server still reads `template_id`, so
they save and print as before; `GET /quotation-templates` is no longer called by any screen.

How Salesforce and Dynamics do it: neither starts a quote from sample content. In Salesforce (CPQ) a quote is made
from the opportunity and its price book, and a Quote Template only controls the printed document, chosen per business
line. In Dynamics 365 Sales a quote is made from the opportunity (or a quick create form) and its look comes from Word
document templates. Both tie the format to the line of business, which is what a division card does here.

## The quotations list shows the amount with GST (2026-11-24)

The Quotations list's "Quote Value" column, its sort and filter, and the header's Total Value show each quotation's
final amount with GST (`grand_total`), what the customer pays. `value` (before GST) is still what P&L, the pipeline
and reports use; the list falls back to it only when a quotation has no `grand_total` stored.

## Totals follow the lines

`_refresh_quote_totals` re-totals a line-priced quotation and stores the result:
- After every line add, edit or delete (`make_crud` `after_write` / `after_delete`).
- After a quote edit, a revision, or a survey-made quotation.
- Before conversion to a sale.

It also re-checks the discount threshold (more than 10% of the subtotal needs an admin). An approved discount keeps its approval while the amount, or the % in % mode, is unchanged.

A quotation with no lines that was never priced by lines (imported, or typed in the Quotes form) keeps its typed value. Builder quotations total from their sections.

A percentage discount is set only through `POST /quotes/{id}/save-total` (`discount_pct`). A plain quote edit can't change it.

## Deal price (a round figure, 2026-11-24)

Some deals close at a round figure ("₹5,00,000 all-in") instead of a negotiated discount. The workspace's
Totals bar has a third discount mode, **Deal**: type the agreed figure and say whether it is **incl. GST**
(the amount payable) or **excl. GST** (the value before GST; GST is then added on top).

- Stored on the quotation as `deal_price` + `deal_price_basis` (`incl` / `excl`), set only through
  `POST /quotes/{id}/save-total` (`{"deal_price": 500000, "deal_price_basis": "incl"}`); sending `discount` or
  `discount_pct` without `deal_price` (or `deal_price: 0`) goes back to an ordinary discount.
- `lc.quote_total(..., deal_price=, deal_basis=)` works the discount back: incl. GST, taxable =
  (deal − transport × (1 + GST if GST is charged on transport)) ÷ (1 + GST); excl. GST, taxable = deal − transport.
  An incl. GST deal is the grand total exactly (never rounded again; a paisa left by GST shows as round off).
  An excl. GST deal keeps the division's usual rounding of the grand total.
- The discount is stored as rupees (`discount`), so orders, invoices and P&L read it as before. It follows the
  lines: adding or removing a line keeps the deal price and changes the discount. If the lines fall below the
  deal price, the discount is 0 and `totals.deal_met` is false (the workspace warns).
- A deal price above what the quotation comes to without discount, or one that can't cover transport and its
  GST, is refused (400).
- The worked-back discount goes through the same sign-off as any discount (more than 10% of the subtotal needs an
  admin). An approval stands while the deal price and its basis are unchanged.
- PDF and Excel (`quote_pdf.totals_rows`): "Sub Total", "Less : Special Discount (deal price)", "Taxable Value
  (After Discount)", then transport, GST and the total as usual, for every division (also those whose discount
  normally prints as "After Discount" only), so the sheet adds up to the agreed figure.
- Record page: the Discount field reads "Deal price ₹5,00,000 incl. GST (13.11% off)".

## MFG rate and margin (landing price rules)

- **Who sees it:** a line's `cost_rate` (manufacturer's rate) is a landing price. Only admin, accountant and people with *Can see landing price* (`_can_see_cost_prices`) see or set it.
  - It is stripped from every quote-line response for anyone else (`_redact_quote_line`), and from the workspace view.
  - It is never copied to the sales order, and never printed.
- **Markup:** the markup (Master Data → Quotations) is shown only to the same people, since rate ÷ markup would give the cost away.
- **Auto rate:** with `rate_auto`, the rate is `cost_rate × markup` (server-side, `normalize_quote_line`). Typing a rate turns it off; "use × 1.6" turns it back on.
- **Vendor estimates and the markup per quotation / line (D&W, 1.4 – 1.8):** see [DW_VENDOR_ESTIMATES.md](DW_VENDOR_ESTIMATES.md). The markup used is the line's own, else the quotation's, else the division's.
- **Margin panel:** the workspace shows these people a margin panel. Cost (MFG rates, and stock lines' landing price) is set against the value after discount.

## Doors & Windows specification and typologies

- **Spec lists:** spec fields carry the Master Data list they draw from (`quotation_templates.DW_SPEC_FIELDS`).
  - Strict lists refuse other values on save, so an admin adds a new value in Master Data → Lists: series, glass, section company, colour type, make, brand.
  - Colour name and location only suggest.
  - A company's starting values are in `PICKLIST_COMPANY_DEFAULTS` (MADIO's from its Windows Quotation Template, plus "Madio Slim 26", "Madio Slim 29 (Flat Track)" and "Madio Aero 26" from quotations and the series portfolio that used them). They apply only until the company saves its own list: a company that has already saved one adds new values in Master Data → Lists. A new company starts empty, which accepts anything.
  - `dw_categories` (optional, see Typologies below) follows the same rule.
- **Typologies:** the library lives in Master Data → Quotations (`GET/PUT /quote-settings`, settings key `quote_settings`): code, name, pattern, optional category, diagram. `GET /quote-settings/typology-library-defaults` (admin) reads `QUOTE_TYPOLOGY_DEFAULTS` read-only — Master Data's "Load the latest library" button uses it to preview a code update into the editor; `PUT /quote-settings` still does the actual save, so a company's saved library never changes under it on its own.
  - MADIO starts with T-01…T-84. Diagrams are in `backend/assets/brand/madio/typologies/`.
  - Picking a typology fills the line's pattern. The PDF prints the diagram and name in the Typology column; a line's own picture wins.
  - Category only narrows the Quote Workspace's typology dropdown (a "Category" select appears once a line's library has more than one); it is never required and never changes what can be picked.
- **Aluminium rate:** the D&W aluminium 6063 rate (₹/kg) is set in Master Data → Quotations. New D&W quotations start with it (`quote.extra.aluminium_rate`), each quotation can change its own, and it prints as the last term.

## Open, won or lost (`lifecycle.quote_status`)

One rule, used by the Sales Tracker, Going Cold, the quotation workspace and the record chain:

- **A stored closing status** (Won, Lost, Expired) stands. An order conversion stores Won, and the stage never
  overrules it.
- **A stored open status** (only a revision writes one: it "reopens the quote as Sent" without touching the stage)
  stands, unless the stage was entered after that revision (`stage_entered_at` later than `revised_at`). Revised,
  then won, is won; won, then revised, is open again. Without both times it stands, as it always did.
- **Otherwise a closing stage decides.**
  - With the company's quote workflow (`workflow_for("quote")`, passed as `stages`), its terminal stages are won or
    lost as configured, and its open stages stay open whatever they are called.
  - Without it, or for a stage it doesn't list, these names close a quotation (any case):
    - Won, plus the older order stages Adv Received … Delivered: won;
    - Lost and Cancelled: lost.
- **Otherwise** the stored open status (Draft, Sent, Negotiation), else "Sent".

Expiry is separate (`quote_expired`). Only an open quotation can lapse; a lapsed one is neither won nor lost.

Reading never writes: nothing stored is rewritten.

The Quotes list, the Pipeline board and the Command Centre already go by stage.

Before 2026-10-23, a quotation at the Won stage with no stored status read as "Sent". That covered ones moved to Won
by hand, and ones the go-live load wrote as "Won". The Sales Tracker counted them as open pipeline, and a won offer
past its validity read as expired. Tests: `backend/tests/test_quote_status.py`.

## Quotation numbers (auto-number, 2026-12-01)

Like a Salesforce Auto Number field, the quotation number is given by the server when a new quotation is saved and
nobody types or changes it:

- Format `AF-YYMM-NNN`: YYMM is the month it is saved in (IST) and NNN one running number that carries on across
  months, continuing from the latest number already used (`AF-2611-231` is followed by `AF-2612-232`; jags,
  2026-12-02). Revisions read `AF-2612-232 /1` (`_quote_display_no`).
- Every way a quotation is made (Quotations form, Pipeline, Quote Builder, Store Walk, lead / survey conversion,
  Architect Studio, the API) goes through `normalize_quote_template`, which numbers it last, after every check, with
  `server._next_quote_no`. A number sent with a new quotation is ignored.
- Concurrency: a per-company counter in `record_counters` (key `quote_no:<PREFIX>`, e.g. `quote_no:AF`, unique on tenant + key) moved on
  with one atomic `$inc`, so two quotations saved at the same moment never share a number. Before each step the
  counter is raised (`$max`) to the running number already reached (`lc.quote_no_top`: the highest NNN of the latest
  month that has AF-YYMM-NNN quotations; older months / years are history), so quotations loaded from history or
  numbered by older code are never repeated. A save refused after numbering can leave a gap, as in Salesforce.
- On an edit the saved number stands: sending the same number (forms send the whole record) or a blank is fine; a
  different one is refused with 400. Existing numbers are never renumbered.
- Screens show the field read-only with a lock ("Given on save" on a new quotation).
- Data Center CSV import of quotations only updates quotations it names; it can't make one under its own number.
  History keeps its sheet numbers through Admin → Go-live Data and `tools/import_af_sheet_log.py` (which sets the
  server-side `IMPORTED_QUOTE_NO`; nothing a request carries can). A kept number of the current month claims its
  place in the counter (`_reserve_quote_no`), and one the counter already passed is refused.
- Each company has its own prefix (2026-12-02, jags): MADIO `AF`, Lucente Kitchens `LK`
  (`lc.QUOTE_NO_PREFIX_DEFAULTS`), any other company the first two letters of its tenant id. An admin can change it in
  Master Data → Quotations (`quote_settings.quote_no_prefix`, 1-6 letters / digits starting with a letter;
  `server._quote_series`), like a Salesforce Auto Number display format. Each prefix keeps its own running number
  (counter key `quote_no:<PREFIX>`, scan of that prefix's numbers only); saved quotations keep the numbers they have,
  so Lucente's older AF quotations stay as they are and its LK series starts at 001.
- Tests: `tests/test_quote_auto_number.py`.

## Removing line items (2026-12-07)

Anyone whose Role (or a permission set) may **create or edit** quotations can remove a row from one, in the
quotation form and in the quote workspace, without the quotations **Delete** grant. Removing a line is editing the
quotation, as in Salesforce, where editing a Quote edits its Quote Line Items. The Delete grant still decides whether
a whole quotation can be deleted. In code: `make_crud(..., delete_actions=("delete", "create", "edit"))` on
`quote-lines` (`_require_any_action`).

What stays the same:
- scope and divisions: a line on a quotation outside the person's own / team / divisions reads as not found
  (`_quote_line_delete_guard`);
- a quotation that became an order, and earlier versions, keep their lines locked (409, `_refuse_locked_quote_line`);
- each removal is on the quotation's Activity ("Removed <line> (qty, rate)", `line_delete` in the activity trail).

Tests: `backend/tests/test_quote_line_remove_by_editors.py`.

## Revisions

"Revise" copies the lines into a new version. The quotation number then reads `AF-2610-182 /1` on the screen and the PDF (`_quote_display_no`).

## Copying a quotation (2026-12-18)

**Copy** on the quotation page starts a **new quotation** from an existing one (Salesforce's *Clone with related*,
Dynamics 365's *Copy quote*). Revise stays the way to change an offer already sent: same number, next version.
`POST /quotes/{id}/copy` (`quote_copy`), body `{customer_id}` optional. It needs the quotation in reach (view) and the
quotes **create** grant; another company's quotation reads as not found.

- **Carried over:** the current version's lines (pictures, specs, sizes, line discounts, behaviour), division, terms and
  remarks, GST rate, discount (₹ and %), deal price, transport, the per-quotation extras, print layout, Quote Builder
  sections and layout, and the D&W vendor markup. Landing prices on the lines stay server-side and are hidden from
  Roles without "Can see landing price", as on any quotation.
- **Starts fresh:** a new number, today's date, the division's validity, stage back to the start, version 1, approval
  checked again from the discount, Prepared by = whoever copies it, no cash/bank split, no team credit, no follow-up
  log or confidence, no order, payments, files or referral share.
- **Same customer:** customer, contact, referral / architect and GST details are kept. The lead and project are kept
  only while the original has no order, so the copy is another option on the same deal; once the original became an
  order, the copy is not tied to that deal (no project, no D&W opening links) and, like any new quotation, joins the
  customer's open lead or gets a new one (`_quote_parent_lead`).
- **Another customer** (picked in the dialog): name and phone come from their card, GST from their card; the referral,
  project and D&W opening / finish links are left off, and the copy joins that customer's open lead or a new one.
- **Stock:** the copied lines are checked against what is free before anything is written (409 "Not enough stock").
- **Link back:** the copy keeps `copied_from_id` / `copied_from_no`; the record page shows "Copied from" under Details →
  System information (a link when the person may open the original, else just its number). Both quotations get a
  timeline note (log kind `copy`, not counted as follow-up) and an activity entry.
- Like any new quotation, making the copy runs the usual "quotation created" customer notification.

## Tests

`backend/tests/test_quote_formats.py` rebuilds the three sample quotations figure for figure, plus:
- the MFG-rate hiding and markup;
- typologies and strict lists;
- totals following the lines, % discount approval, settings validation, schedules and validity.

`backend/tests/test_quote_branding.py` covers presets and the PDF.

## Product search on quotation lines (2026-10-18)

Quotation and invoice lines are picked with `ProductPicker` (`GET /inventory/lookup`): every word typed is matched on
its own against name, SKU, model, category, colour / finish (`material_finish`) and vendor code (vendor name only for
admin/accountant, the supplier-name rule). The filter button adds Category, Vendor (by code) and Colour / finish,
whose choices come from `GET /inventory/lookup/facets`. Virtual Catalogue items are found by their specification
lines too, and are left out when a vendor is chosen (they carry MADIO codes). The quotation form no longer loads the
whole inventory into a dropdown.

The quote's own division is passed as `division` (both the New Quotation form and the Quote Workspace, in
`ProductPicker`/`ProductGallery`), so a Furniture quote doesn't offer D&W aluminium or MAP texture as a line (Nov
2026). A stock item carries `division` but the Inventory form has no Division field to set it, so most items
(and every one from before this existed) have none — those stay visible to every division rather than vanish; one
explicitly tagged for another division is left out. A Virtual Catalogue item is always division-tagged at import
(`vendor_catalogue.py`), so it's held to the filter strictly. Tests: `backend/tests/test_product_search.py`.

## Quotations form lines are priced lines (2026-10-19)

The Quotations page form (New / Edit Quotation) used to keep its products in `quote.line_items` in its own shape
(`name`, `unit_price`, per-line GST), which the totals engine, the branded PDF and quote→order conversion did not read:
such a quotation had a ₹0 grand total and a PDF without its products, and a product picked from stock had GST added on
top of an MRP that already includes it. Now (`_form_lines_to_quote_lines`, run after every quote save):

* each form line becomes a `quote_lines` row tagged `from_form`, created through the normal quote-line path: a stock
  item picked and not re-priced is `price_auto` (rate = the MRP or its quantity price break as it stands: stock prices are before GST); a typed
  rate stays; a line discount comes off the rate; the division preset sets GST; `_refresh_quote_totals` fills the totals;
* `quote.line_items` is then emptied and `priced_by_lines` set, so PDF, lists and conversion read the lines;
* saving the form again replaces only `from_form` lines of the current version; lines added in the Quote Workspace are
  never touched (the form lists them read-only with "Edit in workspace"); removing every form line deletes them;
* the form shows rates and amounts before GST; GST, discount approval and the grand total come from the server.

Quotations saved the old way are converted the next time they are saved; until then their PDF prints the products
from the old fields. Tests: `backend/tests/test_quote_form_lines.py`.

## A new quote is prepared by its creator unless given (2026-11-04)

The "Prepared by" field isn't on the Quotations form's create modal, so a brand-new quote's `by_user` was left
`""`. For a Role-scoped (non-admin, scope "own"/"team") salesperson, that broke saving straight away: converting
the form's `line_items` into real `quote_lines` (above) goes through the normal `/quote-lines` route, which scopes
the write to quotes whose `by_user` is in the creator's own/team owners — a blank `by_user` is never in that list
(only `leads` treats unassigned as in scope), so every line failed with "Quote not found" on a quote that person
had just created themselves. `normalize_quote_template` now defaults `by_user` to the creator's name on create
when left blank (never on an edit), the same way a new Task defaults `assigned_to`. Tests:
`backend/tests/test_quote_prepared_by.py`.

## Changing Prepared by (2026-12-02)

"Prepared by" (`by_user`) is the quotation's owner, Salesforce-style: printed on the PDF / Excel, used by dashboards,
and the field own / team scope reads. It couldn't be changed anywhere: the Quotations form had no field for it and the
record page showed it read-only. Now it is changed from:

- the quotation record page: **Change owner** in the header, or **Change** beside Prepared by on the Details tab
  (`components/quotes/ChangeOwnerDialog.jsx`);
- the quote workspace: the **Prepared by** picker beside "Offer valid until";
- the Quotations form (new or edit): the **Prepared by** picker (blank on a new one = the person saving it).

All three pick from the team list (`StaffPicker`) and save with `PUT /quotes/{id}`, so the quotes edit grant applies.
On an edit `normalize_quote_template` accepts a new name only when it is an active user of the company (400
otherwise); an unchanged older name (someone who has left) is kept as it is. The change is in the quotation's history
like any other edit. When the same form save also carries the form's lines, they are rebuilt after the owner moved; `_FORM_LINES_QUOTE` lets that one quotation through `normalize_quote_line`'s owner scope so the lines aren't dropped. A person on own scope who hands a quotation to someone else no longer sees it, as in Salesforce.
Tests: `backend/tests/test_quote_prepared_by.py`.

## Payment Schedule was missing from the PDF whenever a quote had only one stage (2026-11-04)

MADIO's own payment plans have a single "100% advance" stage for quotes up to ₹1,00,000 (D&W, Furniture) or
always (MAP). The branded PDF's Payment Schedule box only printed when the resolved schedule had **more than
one** stage (`len(schedule) > 1`), silently dropping it from the document the customer signs for the common
single-stage case — while the Quote Workspace itself always shows the card (`ws.payment_schedule.length > 0`).
Fixed in `quote_pdf.render` (`if schedule:`, matching the function's own docstring — "printed when it has
stages"). Tests: `backend/tests/test_quote_branding.py::test_payment_schedule_prints_even_with_a_single_stage`.

## Furniture's payment split above ₹1,00,000 corrected to 80/20 (2026-11-04)

The Furniture preset's `payment_plans` and terms text said 70% advance with PO / 30% before dispatch for orders
above ₹1,00,000, but MADIO's real Furniture quotes (Sumadhura Homes, Elementz, Jul 2026) run 80% / 20%. Corrected
in `COMPANY_PRESETS["madio"]["Furniture"]` (both the `payment_plans` stages and the matching terms line). The
₹1,00,000-and-below tier (100% before dispatch/delivery) and every other division are unchanged.

## Furniture's payment split above ₹1,00,000 is 90 / 10 (2026-11-11)

The Furniture terms taken from MADIO's quotation sheet say customised orders are confirmed on a 90% advance, with
the balance before delivery, while the printed payment schedule still showed 80% / 20%. The owner chose the terms:
`payment_plans` is now 90% "Advance with PO" and 10% "Before delivery". The schedule is worked out from the preset
each time a quotation is opened or printed, so Furniture quotations above ₹1,00,000 that were already raised also
print 90 / 10 from now on. The ₹1,00,000-and-below tier and every other division are unchanged.

## Choosing products by picture (2026-10-19)

`components/ProductGallery.jsx`: a picture grid of stock items ("Stock items") or Virtual Catalogue products ("Made to
order"), opened from **Pictures** in the Quote Workspace toolbar and **Choose by picture** in the Quotations form.
Search matches every word against name, SKU, model, category, colour / finish and vendor code; category chips, a vendor
select (codes; names for admin/accountant), a colour / finish box and "Available only" narrow it; "Show more" pages
through 40 at a time. Tap cards to choose several, set each quantity, then **Add to quotation**: each becomes a line
priced like any stock line (MRP or quantity price break, before GST; the division's GST added on the total). The Furniture formats
(catalogue: picture, model, colour, description; price list: picture, MRP vs offer) print the item's picture.

Thumbnails: `inventory.thumb` (about 280 px JPEG), made once per picture after every inventory save
(`_inventory_after_write`, keyed by `thumb_key`) and, for pictures saved earlier, the first time the gallery shows the
item. `GET /inventory/lookup` takes `thumbs`, `offset`, `source` (stock | virtual) and `in_stock`; without `thumbs` it
stays light for the text picker. Tests: `backend/tests/test_product_search.py`.

## Store walk: quoting on a phone in the showroom (2026-10-19)
Sales → Store Walk Quote (`/quotes/walk`, also the card at the top of Quotations; the `quotes` grant):
- **Customer first.** The bar at the top links the quotation to a saved customer (search by name or phone, or add
  one) or notes a new walk-in by name and phone. "Make quotation" asks for the customer if none is linked yet.
- **In our store / Vendor catalogues.** Two tabs, one source each (so "Show more" pages correctly): what stands in the
  store (stock items, with floor, stock badge and "Available now"), and made-to-order products from vendor catalogues
  (the Virtual Catalogue, at MADIO's price).
- **Add a product by hand.** For something from a vendor's book that isn't in the CRM: name, size, colour / finish,
  price per piece before GST, quantity, room and an optional photo (shrunk on the phone to a small JPEG). It becomes
  a typed-rate line (`sku` empty, rate before GST) whose `specs` (size, colour) print under the name and whose photo
  prints beside it. The server keeps only short spec text and a JPEG / PNG / WebP data image up to 350,000
  characters (`_form_line_specs`, `_form_line_picture`). Since 2026-12-14 it gets the next MV code and joins the
  Virtual Catalogue (see "Products added by hand get an MV code"); importing a vendor's products with their landing
  prices stays with landing-price holders (Vendor Brochures).
- **Find products by place.** Chips for the showroom floors (Ground Floor upwards) and the other places stock stands
  in (Showroom, Warehouse, Godown…: any location two or more items share, grouped however it was typed; status words
  like "Sold" or "Missing" are left out). Earlier only "nth Floor" locations showed, so MADIO's stock (Showroom /
  Warehouse / Godown) got no chips. Floor chips (Ground Floor … 4th Floor) come from the items' `location`
  (`GET /inventory/lookup/facets` → `floors`, showroom floors only, so notes like "Sold" or "Godown" are left out)
  and narrow the store list (`GET /inventory/lookup?source=stock&floor=`). Search
  works as everywhere (name, code, colour, category, vendor code). Every card shows its floor.
- **Scan a tag.** On phones whose browser can read barcodes (Chrome on Android), the scan button reads a barcode or
  QR code on the tag and adds the product with that SKU.
- **Rooms.** Products go into the room chosen at the top (Living Room, Dining, Master Bedroom… or a new one). The
  room becomes the line's `group`, so the PDF prints the products room by room with subtotals.
- **Basket.** Quantities, the room, and a special rate (before GST; it switches off MRP pricing for that line) can be
  changed. The total shown is an estimate from the MRP and price breaks. The basket stays on the phone until the
  quotation is made, so a reload or a lost signal loses nothing.
- **Make quotation** saves it in one request (`POST /quotes` with `line_items`: sku, qty, `group`, MRP-based rate). The
  server prices the lines as usual: MRP, price breaks, division GST. A walk-in typed by name and phone is linked to the
  customer with that phone if there is one.
- **Share.** The PDF can then be shared straight to WhatsApp or email from the phone's share menu (or downloaded),
  with a WhatsApp message and a link to the Quote Workspace for further changes.

Tests: `backend/tests/test_store_walk.py`.

## Quotation form on a phone (2026-10-19)
Each product line stacks on a phone: the product search takes the full width, then rate / qty / discount, then the
amount. "Add Product / Stock Item" puts the cursor in the new line's search, and the results scroll into view.
Before, the line kept its desktop grid on a phone: the search box was a few characters wide and its list opened
below the visible part of the form, so products could not be picked there.

## Stock on quotation lines (2026-10-22)

New Quotation, Store Walk and the Quote Workspace show, for each line taken from stock, whether there is enough:
- **In stock (N avail.)** in green when there is enough;
- **Only 2 free · lower by 1** in red when there is only part;
- **Not in stock · can't be added** in red when there is none.

Rules:
- **Available** = on hand − what confirmed orders hold (reservations). Open quotations hold nothing.
- The same item on several lines (another room, picked twice) shares its stock, in line order.
- Made-to-order (Virtual Catalogue) and typed-by-hand lines are not checked.
- MAP and D&W quotations are specifications (finishes, openings; `docs/HYBRID_FULFILMENT.md`): their lines are
  not checked even when the code is a stock item, and show "Available option" instead of "Not in stock · N to
  order". A line given the type `stocked_furniture` is checked; one given `custom_requisition` is not.
- Since 2026-12-17 a stock line can't ask for more than is free (docs/STOCK_FLOW.md "Never more than is free"): the
  quotation is refused (409) and the screens stop the save first. Extra pieces go on a separate line typed by hand,
  which is ordered from the vendor.
- Nothing changes on the PDF or the totals, and nothing is reserved until the quotation becomes an order.

Code: `lc.stock_split` (pure), `POST /quotes/stock-check` (`{division?, lines: [{sku, qty, behavior?}]}` → per line
`{available, on_hand, from_stock, to_order}` or null), `lib/useStockCheck.js`, `StockSplit` in
`components/ProductPicker.jsx`. Tests: `tests/test_quote_stock.py`.

## Phone layout of the quote workspace
Below 768px the workspace shows each line as a card (description, W / H / Qty, MFG and rate, amount, then the
typology / picture / specification details; group headings and subtotals between them) instead of the table,
so nothing sits off-screen. From 768px up the table is unchanged. Only one of the two is ever in the page
(`useIsPhone` in `QuoteWorkspace.jsx`), so the `quote-line-*` test ids are not duplicated.

## Doors & Windows typology library (MADIO)
84 typologies, `T-01` to `T-84`. `T-01`–`T-17` cover every pattern the Windows Quotation Template's own sheets use
(3 Track 3 Shutter, 3 Track 2+1, 4 Track 3+1, openable + fixed, fixed 1 / 2 / 3, exhaust-fan gap, louvered
ventilator) and the doors, L-corner and U-profile railing glass of its measurement sheets; `T-18`–`T-84` are MADIO
Quote Generator with Design Library.xlsx's 75-design Typology Library sheet, less the handful whose pattern was
already identical to one of T-01–T-17. Each also carries a `category` (the spreadsheet's "Design Category") for
the Quote Workspace's optional typology filter.

Their pictures are drawn by `backend/tools/gen_typologies.py` (`python backend/tools/gen_typologies.py`, re-run it
after changing a drawing, needed after editing `SPECS`): elevation views in the trade's conventions — diagonals on
a fixed pane, an arrow on a sliding shutter, the hinge triangle on an opening one, a crosshatch on insect mesh, a
triangle from the top or bottom edge on a top-hung/hopper vent, a chevron on a bi-fold/slide-&-fold panel showing
which way it stacks — charcoal frame, tinted glass, transparent background. Composite typologies (a vent or
fanlight band above/below a row of shutters, a shopfront's multi-door front) reuse the same row of panes inside a
`stack` builder's horizontal bands, so one drawing primitive covers many codes; a few multi-part typologies (e.g.
a vent only over part of a wider opening) are drawn as a close, honest simplification rather than pixel-exact.
`tests/test_dw_typologies.py` keeps the library, the drawings and the template's patterns in step. A company that
has saved its own typology list keeps it — these are the starting set until it does, or until an admin clicks
"Load the latest library" in Master Data → Quotations and saves what they see.


## Versions and saved PDFs
Every revision stays at hand. **Revise** first saves the current version's PDF in the quotation's Attachments
("… Version 2.pdf", category Quotation), then copies its lines into the next version. The **Versions** tab opens any
version's PDF or Excel (`GET /quotes/{id}/pdf?version=N`, `/xlsx?version=N`: that version's lines; customer, terms and
discount as they are now, so the saved copy is the exact one). **Attach final PDF** (`POST /quotes/{id}/final-pdf`)
saves the finalized quotation's PDF; it is also saved on its own when the quotation becomes a sales order. Each copy is
saved once per version (`documents.quote_version`, `quote_pdf` = version | final); a copy that can't be saved (no file
storage) never stops the revision or the order (`server._keep_quote_pdf`).

The Excel workbook's logo and product pictures use a two-cell anchor (the way Excel itself saves pictures):
openpyxl's default one-cell anchor is skipped by some spreadsheet apps, which is why the MAP logo could be missing.

## Record page (2026-11-20)

A quotation opens on its own Lightning record page, `/quotes/:id` (`pages/QuotePage.jsx`, built from the shared
`RecordPage`; see `docs/RECORD_PAGES.md`). The list's quote number, global search, and the Quotations related list
on lead, customer and project pages open it; **Edit lines** opens the workspace (`/quotes/ws/:id`, or the Quote
Builder for a builder quotation), whose back link returns here.

`GET /quotes/{id}/context` reads the quote exactly as the workspace does (`_quote_or_404`: own / team scope, Role
divisions, company; the same `_quote_view`, so lines carry no landing price for staff who may not see one) and adds:

- `records`: the lead it came from (`lead_id`), the order(s) made from it (`sales.quote_id`), the project (the
  quote's `project_id`, a project with `quote_id`, or one on its order), and the invoices and vendor POs on its
  order. Each only when the Role opens that module (`_context_records`), and only the fields a row shows
  (`_QUOTE_CONTEXT_FIELDS`: never a cost, landing total or cash part);
- `customer` (with the customers grant), `sale` (the order, so the page offers it instead of converting again);
- `deal`: quoted, and with the sales grant ordered / received / balance from the live orders' `value` and `paid`;
- `version_list` (`quote_versions.summaries`) and the activity trail.

Tabs: **Line items** (the current version, read-only, grouped by room with subtotals and the totals), **Activity**
(`ActivityTimeline` + history), **Versions**, **Details** (pricing, approval, margin for landing-price holders,
payment plan), **Related**. Actions: WhatsApp, Preview / Export, Edit lines, Revise, Convert to sale (admin, not
while a discount is pending or rejected) or the order once converted. The stage Path saves through `PUT /quotes/{id}`
(lost stages ask why).

## Comparing versions (2026-11-20)

`GET /quotes/{id}/versions/compare?older=&newer=` (defaults: the version before the current one, and the current
one; either order; 404 for a version the quote doesn't have, 400 for the same one twice) returns lines `added`,
`removed`, `changed` (each change with before and after: description, room, qty, rate, discount %, W, H, amount),
`unchanged`, and the lines' totals with the difference. `backend/quote_versions.py` is pure and sends only selling
figures.

A revision now stamps each copied line with `origin_line_id` (the id it was first made as), so a line is followed
through every version even when it is renamed. Lines copied before this have none and are paired by product code
(else description) and room, in order. An earlier version's header discount, transport and GST were overwritten by
later saves, so versions are compared on their lines' total. Tests: `backend/tests/test_quote_page.py`,
`frontend/src/pages/QuotePage.test.jsx`.

## Stock prices are before GST

Every price kept on a stock item or a Virtual Catalogue item (`mrp`, `price_tiers`, landing `cost`) is **before
GST**. GST is worked out only on the quotation (its `tax_pct`, on the total) or invoice (per line `tax_pct`):

- a stock-picked line's rate is the MRP, or the quantity break it reaches, as it stands (`_auto_price`,
  `lc.tier_price`; screens `rateFromMrp` in `components/ProductPicker.jsx`): nothing is divided by 1.18;
- the price-list PDF prints the item's MRP beside the offer rate unchanged (`_branded_quote_pdf`);
- Store Walk's "approx. total incl. GST" adds each line's GST to the before-GST amounts;
- labels on stock / catalogue prices say "before GST" (Virtual Catalogue, Store Walk hand-added products, the
  generated catalogue PDF note, the Studio's indicative price).

## Customer's name only, no phone (2026-11-24)
Some customers (often ones an architect brings) won't give a phone number. The New Quotation form, Architect Studio boards
(`docs/ARCHITECT_STUDIO.md` section 10) and Store Walk ("Phone (optional)") take the customer's name alone:
`components/NameOnlyCustomer.jsx` sets `customer` with `customer_id`, `project_id` and `phone` empty. No customer record is made
(`relations.link` needs a phone for that); link one later from the picker once the number is known. The PDF and Excel print the
name and leave out "Contact No." when there is no number (`quote_pdf.py`, `quote_xlsx.py`).

## Architect or referral on a quotation, and trace back (2026-11-24)
A quotation keeps who referred it whatever its customer is, a name-only one included (docs/QUOTATIONS.md "Customer's name only").
- Fields: `reference` (text, printed as "Ref"), `reference_type` / `reference_id` (architect / partner / customer / staff / contact, the
  lead's `ReferencePicker` on the New Quotation form's "Architect / Reference"), and `architect_id` / `architect_name` when it is an
  architect. Checked by `server._shape_quote_reference` (through `_shape_lead_reference`: a link to a record that isn't there is dropped,
  new text without a link clears the old one). `GET /leads/reference-options` opens with the Leads or the Quotes grant.
- A new quotation with no link takes it from its lead (reference link, else the lead's architect), else its project's architect.
  Lead → quote now copies the lead's Reference text (else its source as before).
- Quotation page: the architect / referral in the highlights, Details and a side card, linked to the contact card (or customer) when the
  Role opens it (`GET /quotes/{id}/context` `reference_link`). Tab **Customer history** (`trace`, `server._quote_trace`): showroom visits,
  other quotations, orders and meetings of the same person or deal, by customer, lead, its walk-in, phone, project, and for a name-only
  quotation the exact same name on records with no customer and no phone; meetings with the quotation's architect are marked. Each list
  only with that module's grant and scope (`_context_records`).

## Products added by hand get an MV code (2026-12-14)
Jags' ask: "model number for manually added products … should also be auto generated when manually added to a
quote", and he chose MV numbers. A product typed onto a catalogue-style quotation (Furniture, Kitchens, Wardrobes)
with no product code, from the Store Walk "By hand" sheet, the Quotations form or the Quote Workspace, gets the next
MADIO code (`MV-0001` series, `_virtual_codes`, clear of stock codes) on its first save that has a name:
- the line's `sku` and `model_no` become that code (`hand_code: True`), and the save's answer carries it;
- a Virtual Catalogue item is made under it (`origin: "quote"`, `source_quote_id`, `source_line_id`, name, MRP = the
  line's list price or rate, size, colour, photo; cost 0, no vendor), so the product can be found and quoted again;
- while the item is only that line's, it follows the line (name, price, size, photo); a line deleted before anything
  else used the code takes the item with it; the Quotations form, which saves its lines afresh, keeps the same item;
- a save sent with the code blank (a screen holding the line from before its code came) keeps the code.

Not given a code: D&W openings and MAP areas (specifications, not products), service lines (SAC), typology lines and
lines whose model number was typed. Partner products picked from the Virtual Catalogue now print their MV code as
their model number (`_products_by_sku`).

Code: `_give_hand_product_code` (from `_quote_line_after_write`, one save per line at a time), `_drop_hand_product_item`
(after delete), the blank-code guard at the top of `normalize_quote_line`.

How the big CRMs do it: Salesforce needs every quote line to point at a Product (CPQ teams keep a placeholder
"custom item" product and type over its name, so the item is never reusable); Dynamics 365 "write-in products" have
no number at all. Giving each hand-added product a real catalogue code is a step past both, and it is the same MV
series the partner catalogue already uses.

Tests: `backend/tests/test_quote_hand_codes.py`, `backend/tests/test_store_walk.py`.

## Quotation clean-up, December 2026

A review of quotations end to end, for Furniture, Madio Architectural Plasters (MAP) and Doors & Windows (D&W), asked
for by jags on 2026-12-15. Tests: `backend/tests/test_quote_cleanup.py`.

How the big CRMs do the same things, for comparison:

- **Salesforce CPQ:** quote lines always belong to one quote and are never moved between quotes; a discount past the
  approval rule's threshold sends the quote back for approval whenever the discount grows (Advanced Approvals
  re-evaluates on every save); the quote document template prints the company's own tax ID and remittance details
  from the company profile, and each "quote template" can override them.
- **Dynamics 365 Sales / Finance (India GST):** the quote prints the legal entity's GSTIN and bank account from the
  legal entity setup, overridable per operating unit; the customer's GST type (Registered / Unregistered) decides
  whether a GSTIN is printed; a closed (won) quote is read-only and is reopened only by revising it.

What changed here, in the same spirit:

### Saving the totals keeps what you didn't change

`POST /quotes/{id}/save-total` without `discount` keeps the ₹ discount already on the quotation; only a new `%`
(different from the saved one) or a deal price replaces it. A negative discount or transport is refused. The
Quotations form sends the discount % only when it was changed, so re-saving the form no longer wipes a ₹ discount or
a deal price set in the Quote Workspace.

### Sign-off follows the discount

- A deal price works the discount back from a fixed figure, so lines added after an admin's sign-off raise the
  discount itself: the quotation asks for sign-off again. A % or ₹ discount on more lines is the same or a smaller
  share, and its sign-off stands, as before.
- Typing a bigger subtotal on a plain edit no longer clears a sign-off that is waiting or was refused. Taking the
  discount down (or off) still does.
- Convert to Sale checks the sign-off on fresh totals, after `_ready_to_convert` re-totals the lines.

### Quote Builder discounts need sign-off too

A Quote Builder quotation (priced by its sections) now keeps the same totals as any other quotation: `subtotal`,
`value` (before GST) and `tax_total`, so its order books its GST. Its item discounts go through the same threshold
(`lc.needs_approval`) and wait for an admin's Approve past it. A revision rechecks them from its sections
(`_builder_approval`), so revising doesn't drop a waiting sign-off.

### Numbers a line accepts

- Quotation lines: quantity, rate, width, height, MFG rate and list price are 0 or more; wastage is 0 – 100%; a
  description is up to 1,500 characters (longer ones could not be laid out on the PDF).
- A line can't be moved to another quotation or another version. A new line goes on the version being worked on.
- A D&W line sent without `dim_unit` is measured in millimetres (it used to bill 1200 × 1500 as 18 lakh sft).
- Quote Builder rows: nothing below zero, a discount up to 100%, GST up to 28%. A negative quantity is refused when
  saved (a blank or 0 one still counts as 1); an older saved row with one prices at nothing, not as one unit.
- A quotation's version moves only with Revise; a plain edit that sends another version is refused.
- `GET /quote-lines` lists only the lines of quotations the person may open (own / team / division scope).

### A converted quotation isn't marked Lost

A quotation that became an order can't be moved to a lost stage, and its division can't be changed (the division
sets how its lines are measured and rounded). The order is cancelled instead. Moving a quotation to Won by hand
(the Pipeline board) is unchanged.

### Our GSTIN and bank details on every quotation

Every printed quotation (PDF and Excel) shows MADIO's own GSTIN in its header box ("Our GSTIN") and the bank details
at the end. Each comes from the first place it is saved, and nothing is made up:

1. the division's own, in Master Data → Quotations → "Our GSTIN and bank details on quotations";
2. the division's standard preset (Furniture's HDFC account, as before);
3. the company's Company & GST record (the one its tax invoices print).

The header also shows the customer's GSTIN as the quotation's GST details state it: an Unregistered buyer prints
"NA" even when their customer card holds a GSTIN. The Excel copy now carries the same GST lines as the PDF (name as
per GST, place of supply), and text starting with "=" is kept as text, never run as a formula.

### Other printing fixes

- A quotation with only a stored amount also prints its "Total Before GST" (MAP), not ₹0.

- A typed or imported quotation with no lines prints the amount it was saved with, not ₹0.
- A quotation saved without a GST rate prints its terms at 18%, the rate it is billed at.
- The public link's total is the sent version's when the quotation was revised since.
- The picture price list layout can be chosen only on Furniture, Kitchens and Wardrobes quotations.
- A D&W survey whose quotation could not be made is given back, so it can be quoted again; a second click on a survey
  quoted by someone else says so without opening a quotation the person can't see.

Left for later: D&W invoices made from an order bill to 2 decimals of sft and don't round down as the quotation does;
Telugu and Hindi text prints as boxes (the PDF fonts have no Indian scripts); expired quotations can still be
converted.

## Deal health and readiness

From the MADIO CRM redesign page (Dec 17 2026). An open quotation's page shows, under its stage path:

- **Deal health**: Good, Fair or Poor with the reasons. Fair after 7 days with no call, visit, WhatsApp, note or
  follow-up task done (calls on its lead or customer count), after 3 revisions, or when the offer runs out within
  3 days. Poor after 14 quiet days, 45 days since it was raised, or once the offer has run out. Also a highlight.
- **Next step**: one plain line (call today, revise the offer, what an order still needs, or ask for the order).
- **Stage tip**: what to do at this stage (New, Qualified, Quoted, Negotiation).
- **Needed before sales order**: customer linked, GSTIN (business buyers only), delivery address, discount approved,
  offer still valid. Advice only: Convert is not blocked. After it's won, the side panel shows the order money,
  vendor POs, invoices, project and the architect's share as before.

Salesforce Path (key fields and guidance per stage) and Dynamics business process flows (fields each stage needs,
optionally blocking) are the models; Einstein opportunity scores need paid add-ons, so the rating here is rules.
Nothing in the panel reads prices, costs or cash (backend/quote_health.py).
