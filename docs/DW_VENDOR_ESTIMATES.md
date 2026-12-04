# Doors & Windows: quoting from a vendor's estimate

MADIO Doors & Windows (MDW) buys its openings from a manufacturing partner (AlDoor). The vendor sends an **estimate**:
the opening's overall width × height, one or more product options and a rate per sq. ft. (before GST). MADIO's own
quotation then prices each opening from that rate, as the D&W working sheet does:

| Step | Working sheet | CRM |
| --- | --- | --- |
| Sft | `W × H / SftDivisor` (90,000) × Qty | `lifecycle.calc_line` (`MM_PER_SFT = 90000`) |
| Rate / Sft | `MFG ₹/Sft × Markup` | line `cost_rate` × markup (`lc.markup_rate`) |
| Amount | `Total Sft × Rate` | `calc_line` (exact area, not the 2-decimal figure) |
| Taxable value | `Sub Total − Discount %` | `lc.quote_total` (`discount_pct`) |
| GST | `(Taxable + Transport) × 18%` | `tax_transport` (D&W preset) |
| Net payable | `ROUNDDOWN(…, -2)` | `round_to = 100`, `round_mode = "down"` |

`backend/tests/test_dw_vendor_estimate.py` holds the CRM to the sheet's figures at markups 1.1, 1.4, 1.5, 1.6, 1.8 and 2.0.

## Markup: 1.1 – 2.0, for the quotation or a line

- The D&W preset carries `markup_range: [1.1, 2.0]` (MADIO; other companies/divisions: any factor) and the default
  `markup` (1.6, Master Data → Quotations).
- **The quotation's markup** (`PUT /quotes/{id}/markup` `{markup, apply_to}`) is kept in `quote_costings` (one per
  quotation, tenant-scoped, never on the quote record). Lines priced from their MFG rate (`rate_auto`) follow it;
  `apply_to: "all"` also puts lines with their own markup or a typed rate back on it.
- **A line's own markup** (`quote_lines.markup`, the small "×" box under the MFG rate in the workspace) wins over the
  quotation's. Blank = the quotation's.
- Order: line's own → quotation's → division default (`dw_vendor_estimate.effective_markup`). Outside the range is
  refused (400) on every path.

## Reading a vendor estimate

Quote workspace → **Vendor pricing** bar (D&W, people who can see landing prices) → **Add from vendor estimate**:

1. `POST /quotes/{id}/vendor-estimate/read` (multipart `file`, .xlsx up to 5 MB) reads the workbook
   (`dw_vendor_estimate.read_estimate`): the overall Width / Height (mm, cm, m, inch or ft → mm), the price table (any
   heading row with a description and a rate column; optional option no., W, H, qty, area columns), the GST %, and the
   terms / transport / lifting lines as notes. Nothing is saved. When the estimate says its options are
   **alternatives** ("select either…"), only the first is ticked.
   A sheet with no single price table but one **sizes table** (Description | Width (mm) | Height (mm) | Qty …) followed
   by **option blocks** ("OPTION 1 – 5 MM CLEAR TOUGHENED GLASS …" then "Total Area | 63.98 | Rate (₹/sq.ft.) | 2650")
   is read by `_option_estimate`: panels of one height side by side (or one width stacked) make one opening, priced
   once per option at that option's rate (the block's total area as the vendor's sft, else W × H ÷ 92,903.04);
   panels of different sizes stay separate openings, each priced per option. Two or more options are alternatives.
   One opening (same location and size) priced under two option numbers also marks the options as alternatives
   (`_same_opening_twice`). MADIO's template for vendors (one row per opening per option: Ref, Option, Location,
   Description, Width (mm), Height (mm), Qty, Glass, Profile, Colour, Rate before GST) reads through the normal table.
2. The dialog shows each option with W, H, qty and the vendor's rate (all editable), a markup for all and per row,
   MADIO's sft (÷ 90,000), the customer rate and amount, the cost at MFG and the margin, and the vendor's own amount
   (they bill ÷ 92,903.04, about 3% less area than MADIO quotes).
3. `POST /quotes/{id}/vendor-estimate/apply` `{estimate, row_ids, markup, group}` adds the ticked rows as millimetre
   lines (`cost_rate` = vendor rate, `rate_auto`, `markup` = the row's own, `estimate_id`) through
   `normalize_quote_line`, then refreshes the totals. The vendor's name is taken out of the description
   (`customer_description`): the quotation says MADIO DOORS & WINDOWS makes the openings. Two alternatives ticked
   together go in groups "Option 1" / "Option 2" with a warning that the total adds both.
4. The estimate (vendor, file name, rows, notes) is kept in `quote_costings.estimates` and listed under the bar.

Specification fields (series, glass, colour…) are left for the person to pick in the workspace: the vendor's wording
rarely matches MADIO's strict lists.

### Window schedules (sizes in feet, some openings per piece)

A site's window list works too, laid out as `S.No | Location | Item | Width (ft) | Height (ft) | … | Qty | Area / Unit |
Total Area | Rate Basis | Rate (₹) | Amount`, with a `Specification | …` row under the table:

- **Units from the heading.** `Width (ft)`, `Height (in)`, `(cm)`, `(m)` are converted to whole millimetres
  (6'11" → 2108 mm); a heading without a unit is millimetres.
- **The rate is the numeric rate column.** Of several "rate" headings (`Rate Basis`, `Rate (₹)`) the first holding
  numbers is the rate; `Rate Basis` (`basis` / `UOM`) says per sq. ft or per piece.
- **Per piece** (`Per Piece`, `Nos`, `Each`, `Set`…): the row keeps `piece_rate`, and its `rate` becomes the piece
  price ÷ MADIO's sft of one opening (4 decimals), so the line still bills by sft and comes to piece price × markup.
  The dialog shows "₹N per piece" under the rate; changing that row's W / H doesn't re-spread the piece price.
- **Location / Room** becomes the line's group (room headings with subtotals on the PDF) unless a group is typed.
- **Specification** fills each line's Pattern; it is kept with the estimate (`specification`).
- **Area / Unit** is per opening (× qty); the vendor name is only read from text above the price table.

## A vendor quote from Procurement

When a Procurement request ([VENDOR_RFQ.md](VENDOR_RFQ.md)) was made from this quotation and a vendor's quote is
received or chosen, the bar offers **Use ⟨vendor⟩'s quote** (`GET /quotes/{id}/vendor-quotes`,
`POST /quotes/{id}/vendor-costs/from-rfq` `{rfq_id, response_id?}`; the chosen one by default). Each request line
that points at a quotation line (`quote_line_id`) and that the vendor priced sets that line's MFG rate: on a
millimetre line the vendor's price for one opening ÷ its sft (W × H / 90,000), else the price as is; the line goes
back to MFG × markup. It needs the Vendor Orders view grant too; supplier names follow `view_supplier_names`.

## Who sees it

Everything here is landing-price data. The routes need `_can_see_cost_prices` and the quotes edit grant (plus scope).
`QUOTE_LINE_COST_FIELDS` (`cost_rate`, `markup`, `estimate_id`) are redacted from every quote-line read for other
staff and never reach a sales order, the PDF or the Excel export; `costing` and `markup_range` are in the workspace
only for cost viewers; the quotation's history says the markup changed, never to what.
