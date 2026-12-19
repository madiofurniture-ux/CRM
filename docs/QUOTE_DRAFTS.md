# Quotation drafts from typed or spoken notes

A rep types or says what the customer wants ("3 seater sofa in grey and a 6 seater dining set",
"living room wall 12 by 10 feet in Marmarino", "two sliding windows 1500 by 1200 mm in black"),
checks the draft the CRM makes, and presses **Create quotation**. Steps 1 to 3 of the plan in the
"MADIO CRM: AI ideas for the sales path" doc: typed or spoken notes (step 1), a photo of a measurement sheet or a
handwritten list (step 2), and learning from the rep's corrections (step 3).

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

## Photos of sheets and lists (step 2)

- **Photo of a sheet** on the notes screen takes a JPG, PNG, WebP or PDF up to 10 MB (`PHOTO_MAX_BYTES`), with or
  without typed notes. `POST /quote-drafts/read-photo` (multipart: `file`, `division`, `text`, `language`; quotes →
  create) checks the file's real type, re-encodes a picture to JPEG at most 2000 px (`po_reader.shrink_photo`, which
  also drops the phone's location and other metadata) and reads it once.
- The photo goes to **Sonnet** (`QUOTE_DRAFT_PHOTO_MODEL`, default `claude-sonnet-5-5`, about ₹2-3 a photo), because
  Haiku misreads handwriting and sizes. The same rules as typed notes apply: the AI writes lines only, and is told to
  ignore any price, rate, total or bank detail written on the sheet and never copy it anywhere.
- The photo is **not stored**: not in the database, not on disk, not in the log. The log row says `source: photo` and
  the cost. So nothing here needs the VPS. The quotation's activity says "Drafted from a photo of the requirement".
- 413 over 10 MB, 415 for anything that isn't a picture or PDF, 422 when the picture can't be opened; a sheet too long
  for one read asks the rep to photograph it in two halves.

## Learning from corrections (step 3)

- On the draft card the rep can swap a match: another option, **Find another product** (the product search, Furniture),
  another **finish** from the MAP finish list, or another **typology** from Master Data (D&W).
- On **Create**, every line whose final choice differs from the AI's pick (`ai_pick`) teaches the CRM the words
  the customer used (`said`, e.g. "l sofa", kept lower case without filler words; D&W drops room words so
  "bedroom sliding window" is kept as "sliding window"). Stored in `quote_draft_memory` (per company, per division;
  `{kind: item|finish|typology, term, value, label, count, by}`), at most 2000 rows a company.
- The server only keeps a value the person could really pick: an item they can look up as themselves, a finish on the
  MAP list, a typology in Master Data. A made-up SKU sent from the browser is dropped. No price is kept.
- The next draft, for anyone in the company, applies a learned word before the AI's own guess; the line shows
  **Learned** and keeps the other options, so the rep can still change it. The longest matching term wins, then the one
  picked most often.
- **Words the drafts have learned** on the notes screen lists them (`GET /quote-drafts/memory?division=`); only an
  administrator can remove one (`DELETE /quote-drafts/memory/{id}`), for a wrong lesson.

## How Salesforce and Dynamics do it

- **Salesforce**: Agentforce in Revenue Cloud can build a quote from a typed request against the price book and
  product rules; it needs the Revenue Cloud and Agentforce licences and per-conversation credits.
- **Dynamics 365 Sales**: no built-in quote-from-text; it takes a Copilot Studio agent built on the quote and
  price-list tables, paid by message.
- Photos: Salesforce reads documents with Document AI / Intelligent Document Processing (Data Cloud, paid per page)
  into records; Dynamics uses AI Builder document processing in Power Automate, which needs a model trained on sample
  forms and AI Builder credits. Neither reads a handwritten list straight into a quote; here the photo goes through the
  same draft-and-check screen as typed notes and is not stored.
- Learning: Salesforce has admin-kept search **synonym groups** ("L-sofa" = "sectional") and Einstein ranking; Dynamics
  relies on relevance search and Copilot prompts. Neither learns from a rep's swap on its own; here the swap itself is
  the lesson, limited to real choices and removable by an administrator.
- Both keep the person's role and the price book's rules, and both stop at a draft the rep confirms, as here.
  (From product knowledge, not checked against their current release notes.)
