# Doors & Windows: manufacturer price lists

MADIO Doors & Windows buys its openings from manufacturing partners. Each partner fills one Excel template with its
standard rates; the CRM loads the filled sheet in one step and the D&W quotation then takes each opening's MFG rate
from it. The rates are before GST (GST is added on the quotation) and are landing-price data.

Code: `backend/dw_price_list.py` (template, reader, matching), the "Doors & Windows manufacturer price lists" block of
`server.py`, collection `dw_price_lists`, screen `frontend/src/pages/DwPriceLists.jsx` (Stock → Procurement →
Manufacturer price lists, `/procurement/price-lists`), and the Vendor pricing bar of the quote workspace
(`components/quotes/VendorPricingBar.jsx`). Tests: `backend/tests/test_dw_price_list.py`,
`frontend/src/pages/DwPriceLists.test.jsx`.

## The template

`GET /dw-price-lists/template.xlsx` (button "Download blank template") makes the workbook for this company:

| Sheet | What it holds |
| --- | --- |
| How to fill | The rules in plain words, with example rows. |
| Prices | One row per product and specification: your item code, product / description *, category, typology code, series *, section company, glass, colour type, colour name, hardware, rate unit * (Per Sq.Ft / Per Sq.M / Per Piece), rate ₹ excl. GST *, min. billable sq.ft, max width / height (mm), lead time, remarks. |
| Manufacturer | Company name, GSTIN, contact, price list date, valid until, GST %, transport, installation, payment terms, warranty, notes. |
| Typologies | The company's typology codes (T-01 …) with their names and categories. |
| Lists (hidden) | The dropdown sources. |

The dropdowns are the company's own Master Data lists (`dw_categories`, `dw_series`, `dw_sections`, `dw_spec_glass`,
`dw_color_types`, `dw_color_names`) and typologies, so a filled sheet uses the quotation's own names. A value that
isn't on a list is allowed with a warning (the manufacturer's product may be new); the rate unit and the numbers are
strict. A blank column means "any" (blank Glass = the same rate for every glass).

## Loading a filled sheet

1. `POST /dw-price-lists/read` (multipart `file`, .xlsx up to 5 MB) reads it: the Prices sheet (or any sheet whose
   headings include a description and a rate), and the Manufacturer sheet's answers. Each row comes back with
   `errors` (no description, no rate or not a number, an unknown unit: the row is left out) and `warnings` (a name
   not on the company's list, no series, the same specification twice). Values on a list are put in the company's
   spelling ("5mm clear" → "5 mm Clear"). The vendor is matched by GSTIN, else by its exact name. Nothing is saved.
2. The screen shows every row with its checks and the matched vendor (or a vendor picker).
3. `POST /dw-price-lists` `{vendor_id, price_list}` loads the rows without errors, each checked again on the server.
   The vendor's Current list becomes **Replaced** (kept); the new one is **Current**.
4. `POST /dw-price-lists/{id}/remove` takes a list out of use (kept as **Removed**); if it was Current, the list it
   replaced is Current again. Quotation lines already priced from it keep their rates.

## Pricing a quotation

On a D&W quotation the Vendor pricing bar offers **Price from ⟨vendor⟩'s price list** for each Current list
(`GET /quotes/{id}/price-lists`, with how many lines each fits). `POST /quotes/{id}/vendor-costs/from-price-list`
`{price_list_id, replace}` prices each millimetre line of the current version:

- **Which row.** Every field the row fills (typology, series, section company, glass, colour type, colour name, and
  category through the line's typology) must equal the line's; blank fields match anything; the line's W / H must be
  within the row's max width / height. The row that fills the most fields wins. Two rows equally exact with different
  rates price nothing (the line is reported, never guessed).
- **The MFG ₹/sft** (MADIO sft = W × H / 90,000): per sq.ft as given; per sq.m ÷ 10.7639; per piece ÷ one opening's
  sft; a min. billable sq.ft lifts a smaller opening's rate so one opening costs at least rate × minimum.
- The line goes back to MFG × markup (`rate_auto`, the markup rules of [DW_VENDOR_ESTIMATES.md](DW_VENDOR_ESTIMATES.md))
  and remembers `price_list_id`. A line that already has an MFG rate keeps it unless `replace` (the screen asks).
- The answer lists the lines not priced and why.

## Who sees it

Every route needs `_can_see_cost_prices` and the Vendor Orders grant (view to see, create to read / load, edit to
remove); the quotation routes also need the quotes edit grant. Supplier names follow `view_supplier_names` (else the
vendor code). `price_list_id` is one of `QUOTE_LINE_COST_FIELDS`: redacted for other staff, never on a sales order,
the PDF or the Excel export. Every read and write is tenant-scoped (`dw_price_lists` in `TENANT_COLLECTIONS`).

Not built yet: keeping the original file in Documents, and a price list for Furniture or MAP.
