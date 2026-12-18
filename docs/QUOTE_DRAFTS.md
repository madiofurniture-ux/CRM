# Quotation drafts from typed or spoken notes

A rep types or says what the customer wants ("3 seater sofa in grey and a 6 seater dining set",
"living room wall 12 by 10 feet in Marmarino", "two sliding windows 1500 by 1200 mm in black"),
checks the draft the CRM makes, and presses **Create quotation**. Step 1 of the plan in the
"MADIO CRM: AI ideas for the sales path" doc; photos (step 2) and learning from corrections (step 3) are not built.

Where: **Draft from notes** on a lead (next to Create quotation) and on the Quotations list.
Files: `backend/quote_draft.py`, routes `/quote-drafts/*` in `server.py`,
`frontend/src/components/QuoteDraftDialog.jsx`, tests `backend/tests/test_quote_draft.py`,
`frontend/src/components/QuoteDraftDialog.test.jsx`.

## How it works

1. `POST /quote-drafts/read {text, division, language}` (needs quotes → create).
   - The AI (Haiku, `QUOTE_DRAFT_AI_MODEL`, about ₹0.10 a draft) only turns the notes into plain lines:
     description, qty, colour/size, W×H with unit or area, finish (MAP), typology and specs (D&W).
     It is shown the division's own **names** (typology codes, D&W series/sections/glass/colours/makes,
     MAP finishes) and never a price, MRP, cost, landing price, cash, margin or bank detail.
   - The CRM then matches each line through its own APIs **as the rep** (`_ask_caller`, as Ask MADIO does),
     so every role and masking rule applies:
     - Furniture: `GET /inventory/lookup` (sku, then search words); best three options, the first put on the line,
       priced at MRP / price breaks; "Only N free in stock" when stock is short.
     - MAP: finish matched to the finish list; W×H in feet becomes sft; a rate only from a MAP item priced per sft,
       otherwise "Rate needed".
     - D&W: typology and specs matched to Master Data (strict lists; a value not on the list is shown as unmatched,
       never saved); sizes in mm (values over 30 with no unit are read as mm).
   - Daily cap per person: `QUOTE_DRAFT_DAILY_LIMIT` (default 60 reads a day). Each read is logged in `assistant_log`
     (`kind: quote_draft`, with the rupee cost).
2. The rep fixes anything on the draft card (customer, lines, item choice, qty, rate, sizes) or removes lines.
3. `POST /quote-drafts/create {draft}` saves through the normal screens: `POST /quotes` (Furniture lines as the
   form's line items, with the stock limit) then `POST /quote-lines` for MAP and D&W. A lead from the lead page is
   linked. Lines that the quote-line rules refuse are listed back, not forced in. Activity: "drafted".
   - D&W openings are priced from the matching price list (`/quotes/{id}/vendor-costs/from-price-list`) **only** for
     people who can see cost and vendor orders, decided on the server; the rate ÷ markup would reveal cost.
     Everyone else gets the openings and prices them on the quotation as today.

Nothing is saved before Create. No cost or markup fields are ever sent from a draft.

## How Salesforce and Dynamics do it

- **Salesforce**: Agentforce in Revenue Cloud can build a quote from a typed request against the price book and
  product rules; it needs the Revenue Cloud and Agentforce licences and per-conversation credits.
- **Dynamics 365 Sales**: no built-in quote-from-text; it takes a Copilot Studio agent built on the quote and
  price-list tables, paid by message.
- Both keep the person's role and the price book's rules, and both stop at a draft the rep confirms, as here.
  (From product knowledge, not checked against their current release notes.)
