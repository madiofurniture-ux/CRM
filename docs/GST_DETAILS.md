# GST details on quotations and sales orders

A quotation and a sales order can carry the buyer's GST details, so the PDF, the order and the tax invoice show the
right GSTIN and split the GST correctly: CGST + SGST inside the home state, IGST across states.

## What we took from Salesforce and Dynamics 365

- **Dynamics 365 Finance / Business Central (India GST)**: the *GST customer type* (Registered, Unregistered,
  Composition, SEZ, Export), the *GST registration number* required for a registered buyer, the rule that the state code
  must match the first two digits of the GSTIN, and the choice of CGST + SGST or IGST from the pair of states
  (company state vs place of supply). SEZ and export supplies always take IGST.
- **Salesforce Revenue Cloud**: tax details defaulting from the account and travelling with the deal: quote lines →
  order products → invoice, with an override on the order.

## Fields (QuoteBase, SaleBase; InvoiceBase already had gstin / place_of_supply / is_igst)

| Field | Meaning |
|---|---|
| `gst_type` | Unregistered (default), Registered, Composition, SEZ, Export |
| `gstin` | 15 characters, checked for shape, state code and the mod-36 check character |
| `gst_legal_name` | Name as per GST registration, when it differs from the customer name (max 120) |
| `place_of_supply` | GST state name (e.g. `Telangana`); blank means the GSTIN's state (the card offers it as "Same as GSTIN"), the home state without a GSTIN, `Other Country` for export |
| `is_igst` | Worked out on save: place of supply ≠ home state, or SEZ / Export |

The home state is `settings.home_state` (default Telangana, code 36). Rules live in `backend/gst_details.py`
(`shape`, `interstate`, `split`, `tax_label_rows`) and are mirrored for the form in `frontend/src/lib/gst.js`.

## Where they come from and go

1. **New quotation**: if the customer card has a valid GSTIN, the quotation starts with it (type Registered, place of
   supply = the GSTIN's state). A GSTIN entered on a quotation or order is written back to a customer card that has none.
2. **Edit**: the *GST details* side card on the quotation and order pages (`components/record/GstDetailsCard.jsx`)
   sends only the GST fields with `PUT /quotes/{id}` or `PUT /sales/{id}`. A bad GSTIN or a type that needs a GSTIN
   without one is a 400 in plain words.
3. **Convert**: the order copies the quotation's GST details. A quotation that has become an order is read-only for
   GST (409, "Change its GST details on the order"), so the order and invoice stay in step.
4. **Order**: GST details can change on a converted order. This does not touch value or GST amount: those still change
   only through Amend order (PR 114 lock). A draft tax invoice of the order takes the new details; an issued one keeps
   what was issued.
5. **Invoice** (`POST /invoices/from-sale/{id}`): GSTIN and place of supply come from the order (or its quotation, or
   the customer card), so an interstate buyer is billed IGST.
5a. **Issued invoice**: GSTIN, place of supply, GST type and name as per GST stay as issued (409 on a change).
6. **PDF / Excel quotation**: the GST row splits into CGST + SGST or IGST once the quotation has a GSTIN or place of
   supply; "GST No." shows the quotation's GSTIN, with "Place of Supply : 36-Telangana" and "Name as per GST".

Quotations without GST details print and behave exactly as before.

## GST rate on quotations

GST on a quotation is often negotiated below 18% (part of the value billed, so an effective rate such as 9%). The
customer's copy then shows the GST in rupees and the grand total, never the percentage. The rate is printed only at
the standard 18% (`gst_details.shows_rate`; a blank rate counts as 18%).

- PDF and Excel (`quote_pdf.totals_rows`, `quote_xlsx`), and so the PDF behind a WhatsApp quotation link: the row
  reads "GST" (MAP: "GST" above the grand total), and CGST / SGST / IGST carry no rate.
- Terms, highlights, a builder quotation's text blocks and the note: "GST @ 9%" / "GST (9%)" is printed as "GST"
  (`gst_details.hide_rate`, only a rate written right after GST / CGST / SGST / IGST; a 50% advance stays). The terms
  stored on the quotation are unchanged, so moving the rate back to 18% prints it again.
- A builder quotation's "GST %" column: "18%" on a line at 18%, blank on any other.
- Quotation page (`QuotePage.jsx`, `quoteGstLabel` in `lib/gst.js`): "GST (18%)" or plain "GST". Staff still set and see
  the rate in the quotation editor (Quote Workspace, Quotations form); invoices are unchanged and print the rate, as
  a tax invoice must.

How Salesforce and Dynamics 365 handle it: neither puts a tax percentage on a quotation by default. Salesforce's
standard Quote carries Tax and Grand Total as amounts, and the quote PDF template prints only the fields chosen for
it; Dynamics 365 Sales keeps Tax per quote product and Total Tax on the quote, both amounts. The rate appears where the
tax engine works it out (Dynamics 365 Finance India GST, Salesforce Revenue Cloud tax treatment), on the invoice side.
So the closest match is what is built here: amounts on the quotation, the rate only where it is the standard one.

## Fits the Finance module plan

The invoice engine, HSN codes, e-way bill Part-A (company GSTIN, godown PIN codes) and Tally export are built in the
Finance module; they read these same fields from the order and invoice.
