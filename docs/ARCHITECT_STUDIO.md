# Architect Studio: audit, design and delivery plan

> **Status 2026-10-17:** Architect Studio (slices 1-5) is merged into `main` and present in both the production API (`1939264`) and the production frontend (`d48a45a`, which lags the API: see [`GO_LIVE_AUDIT_2026-10-17.md`](GO_LIVE_AUDIT_2026-10-17.md) #4). Branch notes below are the original design record (2026-10-12).


Branch `claude/architect-studio-2026-10`, cut from the release-hardening head so the Role enforcement (F14), project scope (F22),
backup tooling and the order-conversion lock are all present underneath it. Nothing here is deployed, merged or migrated in production.

## 1. Audit: what already exists (and is reused)

| Need | Already in the repository | Used how |
|---|---|---|
| Stack | FastAPI + MongoDB (Motor) backend; React (CRA + craco) + Tailwind frontend; Render + Cloudflare Pages | unchanged |
| A catalogue with real pictures, codes and specs | **Virtual Catalogue** (`virtual_items`, MADIO codes `MV-0001`, `/virtual-catalogue` page, `backend/vendor_catalogue.py`). Fields: name, subtitle, division, category, dimensions, features (spec lines), description, `mrp`, unit, lead time, MOQ, `images[]` (JPEG data URLs, 1000 px) and `thumb` (280 px). Vendor name, code, landing cost, markup and margin are **private** (`VIRTUAL_PRIVATE`, `_redact_virtual`) | the Studio's product source. Read through a new whitelist (`studio.card`) so private fields cannot be copied across |
| Stock items | `inventory` (SKU, category, division, mrp, `image_url` shrunk JPEG data URL) | resolvable on a board by SKU; not yet browsable (see limits) |
| A showroom flow | `/virtual-catalogue`: zoom, WhatsApp text, quote builder, **shortlist** on leads and walk-ins (`/shortlist/...`), MAP shade-card layout | kept as is; the Studio is the architect-facing, project-centred layer |
| A branded PDF engine | `catalogue_pdf.py` + `quote_pdf.py` (ReportLab; fonts, `division_preset`, logo in `assets/brand/<tenant>/`, office address and phone) | `studio.render_pdf` reuses the fonts, brand preset, logo path and picture-fitting helpers |
| Quotation engine | `/quotes`, `/quote-lines` (lines carry `sku`, `price_auto`), `quotation_templates`, per-division presets, approvals, conversion lock | Request Quotation (slice 3) creates a normal quote through these |
| Customers and projects | `customers`, `projects` with `customer_id`, F22 participant scope (`_projects_scoped`), `CustomerProjectPicker` | moodboards link to them; project access is checked per project |
| Permissions | Role matrix, `_require_permission`, `_in_scope`, `_scope_owners`, `_may_see_project_financials`, `_can_see_cost_prices` | moodboards ride the **Quotes** grant and its own/team/all scope |
| Durable storage | `storage.py` (SharePoint via Graph; local refused on Render) | needed for new image uploads (slice 4) |
| Tests | pytest suites (1,600+), HTTP-level fixtures, mutation-check practice; CRA build as CI; no component-test tooling beyond `craco test` | backend tests added; UI verified by build and a browser screenshot run |

External (architect) accounts **do not exist**: every login is a staff account with a Role. The Studio therefore serves staff only, and
architects are served through staff-made PDFs. A secure external-access design (expiring, revocable, narrow-scope token) is a later
decision and is not built.

## 2. Genuine gaps (and what is done about each)

| Gap | Status |
|---|---|
| No moodboard / selection-board record | **Built (slice 1).** `moodboards` |
| No project-centred selection view; shortlist is per lead/visitor and has no notes, variants, order or PDF | **Built (slice 1 API, slice 2 UI)** |
| No architect presentation PDF with project, notes, variants and page numbers | **Built (slice 1)** |
| Filter attributes (room, furniture type, material, colour, style, series, glass, hardware, finish type, texture, colour code, application area, sample availability) are not structured fields. Only division, category and free-text specification lines exist | **Open.** Needs an additive `attributes` object on `virtual_items` (and a staff editor), populated from real catalogue data. Not invented. Slice 4 |
| Room / collection taxonomy for the landing page (Living Room, Bedroom, Dining, Office) | Only **category** exists. The landing page offers a collection tile only for categories that really have products; no tile is invented |
| "New arrivals" | Items carry `created_at`; a tile appears only when items were created in the last 60 days |
| Image management: several images per product exist (`images[]`), but no alt text, explicit primary choice, ordering UI, replacement log, or durable (non-Mongo) storage | **Open, slice 4.** Existing pictures are intentional data URLs in Mongo ("this app has no blob store"); new management goes through `storage.py` with metadata only in the product |
| Availability / lead time "only when backed by data" | `lead_time` and `moq` exist on virtual items and are shown when present; stock availability is not shown in slice 1 |
| Related products and accessories | No relationship data exists, so none are shown |
| Datasheet downloads | The Catalogues module holds documents, but products have no document links | Open, slice 4 |

## 3. Data model (additive, backward compatible)

One new collection, `moodboards` (tenant data; registered in `TENANT_COLLECTIONS`):

```
{ id, tenant_id, name, notes, status: "Draft" | "Final", revision (int, +1 on every change),
  customer_id, customer_name, project_id, project_no, project_name,          # snapshots; real links, no new customer/project records
  items: [ { id, sku, dedupe, virtual, name, division, category,              # a REFERENCE to a product by code + a small snapshot
             variant: { finish, colour, material, size }, note, added_at, added_by, added_by_id } ],
  created_by, created_by_id, created_at, updated_at, updated_by, final_at, client_request_id }
```
* **No product is ever copied**: an item refers to `sku`; the card and picture are read live, so a catalogue change shows on every board.
  A product withdrawn later still reads from the snapshot ("Product no longer in the catalogue").
* **Items are embedded**, not a separate collection: one document per board makes every edit a single atomic write guarded by `revision`,
  and a board is capped at 120 items (well under Mongo's 16 MB).
* **Uniqueness:** inside a board, `dedupe` (sku + finish + colour + material + size) is unique, enforced in the write; across boards,
  `(tenant_id, created_by_id, client_request_id)` makes a double-submitted create return the board already made (single atomic upsert).
* **Deletion:** deleting a board deletes only the board (products, customers and projects are untouched). Deleting a customer or project
  does not cascade; the board keeps its name snapshots.
* Indexes recommended (created by the owner during the staging run, nothing automatic): `moodboards (tenant_id, created_by, updated_at)`,
  unique partial `(tenant_id, created_by_id, client_request_id)` where `client_request_id` is a string.

**Migration and rollback.** There is no migration of existing data: the collection is created on first write. No existing document changes.
Rollback = deploy the previous commit; the unused `moodboards` collection can stay or be dropped (`db.moodboards.drop()`), nothing else refers to it.
The settings document `{key: "architect_studio", show_prices}` is also additive.

## 4. Permissions

| Action | Requires | Scope |
|---|---|---|
| Browse the catalogue, product detail | any of Quotes, Invoices, Stock, Leads, Visitors view (`_require_product_view`, same as the Virtual Catalogue) | the company's catalogue |
| See the selling price | the company has switched prices on (administrator, `PUT /studio/config`) **and** Quotes view | never cost, vendor, markup or margin, which are not selected at all |
| List / open / export a board | Quotes view | own / team / all, by `created_by` |
| Create, duplicate | Quotes create | |
| Edit, add/remove/reorder, finalise | Quotes edit, board in scope | a Final board only reopens |
| Delete | Quotes delete, board in scope | |
| Link a customer | any of Customers, Quotes, Leads, Visitors view | the customer must exist in the company |
| Link a project | **Projects view and that project inside the caller's F22 scope** | a reader without access to the project sees no project details on the board |
| Export prices in the PDF | asked for **and** prices on **and** Quotes view | |
Role-less and deactivated accounts are denied by the engine (F14). Hiding a button is never the control: every route checks.

## 5. API (all under `/api`)

| Route | Purpose |
|---|---|
| `GET /studio/config`, `PUT /studio/config` (admin) | effective price visibility, limits; switch prices on or off |
| `GET /studio/products?q&division&category&page&page_size` | one page of cards (small pictures only), totals, facet counts |
| `GET /studio/products/{sku}` | full detail with the gallery |
| `GET /moodboards?customer_id&project_id`, `POST /moodboards` | list in scope; create (idempotent with `client_request_id`) |
| `GET/PUT/DELETE /moodboards/{id}` | open; rename, notes, link, finalise or reopen (needs `expected_revision`); delete |
| `POST /moodboards/{id}/items`, `PUT/DELETE .../items/{item_id}` | add by code (no-op if already there); change note or options; remove (retry-safe) |
| `PUT /moodboards/{id}/order` | reorder (needs `expected_revision`; 409 if the set of items changed) |
| `POST /moodboards/{id}/duplicate` | a copy as Draft |
| `GET /moodboards/{id}/pdf?prices=true|false` | the branded presentation |

**Concurrency.** Every write loads the board, applies the change and writes with `revision = what was read`. A stale caller who named
`expected_revision` gets `409` with the current revision. A caller who did not (adding a product) is retried on the fresh board up to 5 times,
so two people adding different products both keep theirs (tested with a forced interleave).

## 6. PDF design

A4. Cover: logo drawn at its own proportions, board name, "Architect selection", project and customer, selection count, revision and date, notes
box, office address, phone and e-mail from the verified configuration. Then four selections a page (two columns): the picture fitted in its box
(never stretched), name, code, division and category, size, chosen finish / colour / material, note; a small "indicative, confirmed by the estimator"
line on every Doors & Windows selection. Footer on every page: company, contact, board name, revision and "page n of N". An unreadable picture prints
"Picture not available"; the file still builds. Prices print only under the conditions in section 4. Landing cost, vendor details, margins and
internal notes are not in the data handed to the renderer.

## 7. Delivery plan (small, reviewable slices)

| Slice | Content | State |
|---|---|---|
| 1 | Audit; `moodboards` data and API; studio catalogue API; PDF; permissions; 38 backend tests | **done on this branch** |
| 2 | Frontend: Architect Studio page (landing, catalogue grid with filters and paging, product drawer with gallery, moodboard builder, PDF button), navigation, build verified, browser preview | **done on this branch** (see section 9) |
| 3 | Request Quotation: moodboard to a draft quote through the existing quote engine; D&W flagged for the estimator; never overwrite an approved quote | **done on this branch** (see section 10) |
| 4 | Product attributes (filters), image management (alt text, order, primary), datasheets | **done on this branch** (see section 11). Attribute VALUES are not populated: they need verified catalogue data |
| 5 | Staging verification | needs the access and safety gates of the release plan |

## 8. Known limitations (slice 1)
* Staff only; no external architect accounts.
* The catalogue is the Virtual Catalogue; stock-only items can be added to a board by code but are not browsable yet.
* Structured filters beyond division, category and text need the attributes of slice 4.
* Request Quotation, image management and shareable links are not built.

## 9. Slice 2: the screens (what was built and how it was checked)

Routes (all behind `ProtectedRoute page={["quotes","visitors","leads"]}`, the same entry grant as the Virtual Catalogue; every action is checked again by the API):
`/architect-studio` (landing + catalogue), `/architect-studio/boards` (my moodboards), `/architect-studio/boards/:id` (builder). Nav item "Architect Studio" in the Sales app, beside the Virtual Catalogue.

* **Landing/catalogue** (`pages/ArchitectStudio.jsx`): branded header, search (debounced into the URL), division chips and a category filter with real counts, "Collections" tiles only for categories that really hold products (none are shown when the catalogue has no categories), recently viewed (per-browser, guarded `localStorage`), incremental "Show more", skeleton / empty / error + retry states, out-of-order answers ignored. Filters live in the URL, so back/forward keep the context.
* **Product card / drawer** (`components/studio/*`): lazy pictures in a fixed-ratio box with a calm "Picture not available" placeholder (a failed image never breaks the page), gallery with thumbnails, only fields the catalogue holds, price only when the API sends one, D&W "indicative; confirmed by the estimator", options (finish / colour / material / size) recorded when saving, Escape closes.
* **Save flow**: one active board per browser (remembered); otherwise a picker lists open boards or creates one with a single `client_request_id` (a double click makes one board; verified in the browser).
* **Builder** (`pages/Moodboards.jsx`): name, notes, customer/project via `CustomerProjectPicker`, per-item options and note, move up / down (keyboard-friendly reordering), remove, duplicate, mark final / reopen, delete, branded PDF with an "include indicative prices" box only when the API says prices are allowed. Writes are one at a time and carry `expected_revision`; a 409 reloads the board instead of overwriting it.
* **Not built yet:** Request Quotation (slice 3), structured attribute filters and image management (slice 4), drag-and-drop (up/down buttons instead), external architect access.

**Checked:** `CI=true npm run build` compiles with no warnings; `craco test` 7 passed (nav tabs + `studioUtils`); backend suite 1,624 passed; a browser run (Chromium, synthetic catalogue of 4 items, local in-memory server) at 1366 px and 390 px: cards render, search narrows to the matching product, drawer opens, save creates one board despite a double click, board opens, no horizontal overflow on either width, PDF downloads (2 pages, no vendor / cost text). That run caught a real bug (search results were served from `lib/api`'s URL-keyed GET cache because `params` was not part of the key); the query now goes in the URL. Accessibility checked by role/label selectors only; no automated audit tool was run.

## 10. Slice 3: Request Quotation

**Route:** `POST /api/moodboards/{id}/request-quotation` with an optional `{"division": "Furniture|MAP|D&W"}`. Everything else in the body is ignored.
`GET /moodboards/{id}` now carries `quote_requests` (per division on the board: product count, estimator flag, and the live draft `{id, quote_no, status, stage, approval, openable, board_changed}`), and the list carries `quote_nos`.

**Workflow.** Needs Quotes *create*, product view, a board in the caller's scope, at least one product, and a linked customer. Then:
1. The links are re-checked **as this caller** (customer exists in the company; linked project is one they may open, F22). A refusal is explained and nothing is made.
2. Every product must still be in the catalogue; otherwise 400 naming the codes. The board is left exactly as it was.
3. A quote has one division, a board may span several: with one division it is used; with several the caller must choose (400 lists them). One draft per (board, division).
4. The draft is made like `/convert/lead-to-quote`: `normalize_quote_template` (number, GST, terms, validity), `_link` (customer/project relations), FY stamp, tenant stamp; `stage = Quoted`, `status = Draft`, `by_user` = the caller. Lines go through `normalize_quote_line` and `_refresh_quote_totals`, so the **engine prices them** (`price_auto` + the product's selling price → price breaks and GST rules). The Studio never computes a rate.
5. Lines carry: description (name, catalogue size, chosen finish / colour / material / size), `sku`, qty 1, unit, picture, model no. Board notes go to the quote's internal timeline, not its customer-facing remarks.
6. The quote stores `moodboard_id`, `moodboard_name`, `moodboard_division`, `moodboard_revision`, `studio_review {needs_estimator, needs_pricing, reasons}`; the board stores `quote_links.<division>`. Audit rows: `quote/create` and `moodboard/request_quotation` in `activities`. The customer is not notified (a draft).

**Nothing invented.** Doors & Windows lines get **no** price, width, height, series, glass, finish or specification, and the quote is flagged for the estimator ("not a manufacturing-ready quotation"). A Furniture / MAP product with no catalogue price is created unpriced and listed in `reasons`. Quantities are not recorded on a board, so every line is 1 and the quote says so. No landing cost, vendor, markup or margin is ever read.

**Idempotency and finalised quotes.**
* The right to make a division's quote is **claimed atomically on the board** (`quote_claims.<division>`, conditional update) before anything is created; a simultaneous request waits (up to ~4 s) and then gets the same quote, or a 409 "already being made". A claim older than 120 s may be taken over; a quote already made by a dead attempt is found by `moodboard_id` + division and adopted, never duplicated. A failure part-way deletes the half-made quote and its lines and releases the claim.
* A board with a **live quote returns that quote unchanged, whatever its state** (draft, edited, approved, pending approval, Won, in any stage): nothing on it is read-modified-written. Later board edits do not change the quote; the board shows "board changed after this quote was drafted" (`board_changed`), and sales edit the quote itself.
* Only a deleted quote, or one that is Lost / Cancelled, is retired (kept in `quote_history`) and a new draft may then be requested.
* Quote numbers are assigned under a per-company lock, so two boards asking together get different numbers.
* Board revision is not bumped by a hand-off, so someone arranging the board is not given a conflict by it.

**Permissions.** Request needs Quotes create + a board in scope; an unrelated board, another company or a Role-less login gets 403 / 404. Opening the quote from the board needs the caller to be in that quote's own/team/all scope (`openable`).

**Migration / rollback.** None to run: new fields appear on new `moodboards` and `quotes` documents only. Roll back by deploying the previous commit; existing drafts stay as ordinary quotes.

**Customer's name only (2026-11-24).** Some customers an architect brings won't share a phone number, and a customer record needs one.
The board's "Customer won't share a phone number? Enter the name only" (`components/NameOnlyCustomer.jsx`) saves
`PUT /moodboards/{id}` `{customer_name, customer_id: "", project_id: ""}`: the name is checked like any person's name
(`lc.validate_person_name`, 120 characters), the board keeps `customer_name` with no `customer_id` and no project. Request
Quotation then accepts the board: the draft's `customer` is that name, `phone` and `customer_id` are empty (relations.py makes no
customer without a phone), and its timeline notes that only the name was shared. Linking a customer from the picker replaces the
typed name; clearing the link clears it. The PDF and Excel leave out "Contact No." when there is no number.

**Limits.** One quantity per line (no quantity field on boards yet); mixed-division boards need one request per division; the quote is a snapshot, not kept in sync; no external architect access.

## 11. Slice 4: structured catalogue, pictures and datasheets

### 11.1 Audit (what was found, from the code and the deployment, not assumed)

| Question | Finding |
|---|---|
| Where products live | `virtual_items` (MADIO's catalogue, MV- codes) is what the Studio browses; `inventory` (stock) is separate and not browsable here. Fields on a catalogue item: name, subtitle, division, category (free text, optionally checked against the `catalogue_categories` list), dimensions (text with units), features (free "Label: value" lines), description, mrp, unit, lead time, MOQ, sale terms, status, `images[]`, `thumb`; private: cost, vendor, markup, margin. No structured attributes existed. |
| Pictures | `images[]` are re-encoded JPEG **data: URLs inside the product document in MongoDB** (1000 px; thumbnail 280 px in `thumb`), first = primary. They are durable (Atlas) and independent of the app's disk; there is no alt text, no caption, no id, and the existing editor allowed 3 pictures. Quotation lines copy one picture (`image_url`) when a quote is made. |
| Documents | The `documents` collection and `storage.py` (`STORAGE_BACKEND` = `local` | `sharepoint`; `s3` is deliberately refused). Files are served only by authenticated, tenant-scoped routes; `local` is refused on Render (`RENDER=true`) because that disk is wiped on every deploy. `catalogues` (price lists, brochures, shade cards) have a `kind` but no link to a product. No product had a datasheet. |
| Controlled vocabularies that already exist | Master Data → Lists (`PICKLISTS`): `dw_series`, `dw_spec_glass`, `dw_color_types`, `dw_color_names` (MADIO has starting values), `map_finishes`; empty list = anything accepted. These are reused, not copied. |
| Deployed storage (production service `madio-crm-api`) | Render reports: free plan, one instance, **no disk attached**, auto-deploy of `main`. The Render API does not return environment values, and this sandbox cannot reach Render, so **whether `STORAGE_BACKEND=sharepoint` and its credentials are set on production is NOT verified**. Product pictures do not depend on it (they live in MongoDB). Datasheets do: until `GET /api/admin/storage/status` (admin) or `/api/ready` shows `backend: sharepoint` and `persistent: true`, uploads are refused with a reason (HTTP 503). The SharePoint secret exposure (SF-4) is still open. |
| Catalogue inventory | **Production counts could not be read** (no database access, by design). `backend/tools/catalogue_inventory.py` (read-only, counts only, no prices / vendors / picture bytes) produces them: products per division and category, completeness of every field, picture count / size / undecodable or remote references, documents already attached, inconsistent spellings, repeated names, dimension formats, and how many specification lines look like attributes ("Material: Oak"). Run it on staging, then on production with a read-only user. What I could measure: the repository's own stock seed has 643 items, none with a division, 355 with no picture and 288 referring to 274 distinct files under `frontend/public/img`, **all 274 present** (no broken references); the repository holds no virtual-catalogue items. |
| Safe to migrate without touching quotations | Nothing is migrated automatically. New fields are additive and ignored by the quote engine, which reads name, sku, mrp, price breaks, GST, model no and one picture. Candidate attribute values found in specification lines are only counted, to be confirmed by a person. |

### 11.2 Data model (additive; every existing product still loads)

On `virtual_items` (all optional):
* `attributes: {}`: per division (`studio_catalogue.SCHEMA`):
  * **Furniture:** `room`, `material` (several), `finish`, `colour`, `style`, `width_mm`, `depth_mm`, `height_mm`.
  * **D&W:** `series`, `configuration` (Sliding, Fixed, Openable, Ventilator), `profile_finish`, `colour`, `glass_spec`, `width_mm`, `height_mm`.
  * **MAP:** `finish_type`, `texture`, `colour_name`, `colour_code`, `application` (several), `sample_available` (true / false / unknown).
  * Controlled values come from the company's picklists (new, empty: `studio_rooms`, `studio_materials`, `studio_finishes`, `studio_colours`, `studio_styles`, `map_textures`, `map_colours`, `map_applications`; existing: `dw_series`, `dw_color_types`, `dw_color_names`, `dw_spec_glass`, `map_finishes`). A value outside a non-empty list is refused; free text keeps one spelling (the list's, else the one already in use). A key that does not belong to the product's division is refused, never ignored.
  * `dimensions` stays the one printed size with its units. `*_mm` are the product's own size in millimetres, entered by staff for range filtering, never parsed from text, and are not a project opening size. Attributes are for choosing and are not an engineering configuration; the screens say sizes, series and finishes are confirmed before any quotation.
* `image_meta: {<picture id>: {alt, caption}}` and `image_rev` (a counter). A picture id is a hash of its content, so a caption can only belong to the picture it was written for and nothing needs migrating. First picture = primary.
* `documents` rows with `entity_type: "virtual_item"`: `title, doc_type, revision, audience (internal | architect), sku, division, file_version, replaced_at/by` beside the existing file fields. New documents are `internal` until a person marks them for architects.

Migration: none to run. Rollback: deploy the previous commit; the extra fields are ignored. To remove them: `db.virtual_items.update_many({}, {"$unset": {"attributes": "", "image_meta": "", "image_rev": ""}})` and delete the `documents` rows with `entity_type: "virtual_item"` (and their files). Nothing was applied to any real database.

### 11.3 API (all under `/api`)

| Route | Who | Purpose |
|---|---|---|
| `GET /studio/products?division=&category=&q=&<attribute>=&width_min=...` | any catalogue viewer | attribute filters (repeat a key for "any of"; `sample_available=true`). A division must be chosen; a filter the division does not have is a 400. `facets.attributes` / `facets.ranges` list only values products really have |
| `GET /studio/products/{sku}` | any catalogue viewer | adds `attributes`, `image_info` (id, primary, alt, caption), `image_rev`, `datasheets` (managers see all; everyone else only `architect`) |
| `GET /studio/config` | any catalogue viewer | adds `can_manage`, `can_manage_documents`, `attribute_schema`, `datasheet_types`, `limits`, `storage {datasheets_ready, problem}` |
| `PUT /studio/products/{sku}/attributes` | landing-price holders | partial set / clear, validated |
| `POST /studio/products/{sku}/images` | landing-price holders | multipart: file, alt, caption |
| `PUT /studio/products/{sku}/images` | landing-price holders | `order`, `primary`, `meta`, `expected_rev` |
| `DELETE /studio/products/{sku}/images/{id}` | landing-price holders | retry-safe |
| `POST/PUT/DELETE /studio/products/{sku}/datasheets[/{doc_id}]` | landing-price holders + Documents grant | add, edit / replace file, delete |
| `GET /studio/products/{sku}/datasheets/{doc_id}/file` | catalogue viewers (`architect` documents) / managers (all) | the only way to read a datasheet; `?download=true` forces a download |

The generic `/documents` routes treat `virtual_item` as out of reach (list empty, download / delete 404, upload refused), so they cannot be used around the audience rule.

### 11.4 Pictures and documents: rules enforced on the server
* Pictures: extension (JPG, PNG, WEBP), declared type, and the file's real signature must agree; at most 8 MB and 50 million pixels (a decompression bomb is refused); decoded and re-encoded as a JPEG of at most 1000 px, which drops camera / author / location metadata (the original file is **not** kept: this is a deliberate, documented loss); a duplicate picture is refused; at most 8 per product; changes are guarded by `image_rev` (409 when stale) and retried when simultaneous; deleting a picture removes its caption and moves the list thumbnail to the new primary. Quotations already made keep the picture they were made with.
* Datasheets: PDF, PNG, JPEG or WEBP only, name and contents must agree, no path characters, 20 MB, 20 per product. The file goes to `storage.save` (SharePoint under `<tenant>/product_documents/`); only an opaque `sharepoint:` reference is stored, never a link. A replacement is stored before the row switches and the old file is removed afterwards. Where storage would not survive a restart the upload is refused with the reason and nothing is recorded.
* Nothing here edits a quotation, a price or a stock record; the tests assert an approved quote is byte-for-byte unchanged after attributes, pictures, datasheets and a price change.

### 11.5 Screens
Filters (division chosen first; chips from real values; width / height ranges only where products have sizes; Reset), product details (attributes with units, alt text and captions, documents), and **Manage details, pictures and documents** for landing-price holders (details form from the company's lists, picture upload with preview and progress, make primary, up / down reorder, alt text, caption, delete; datasheet add / edit / replace / delete with the storage reason shown when documents cannot be saved).

### 11.6 Not done / owner actions
* **No attribute values are populated.** They must come from verified catalogue data; run `catalogue_inventory.py`, review, then fill them through the manager screen (or tell me the source file to import from).
* Confirm production storage (`/api/admin/storage/status`), and finish the SharePoint secret rotation (SF-4), before anyone uploads a datasheet.
* (Done in slice 5, section 12: the moodboard PDF and the Request Quotation lines now carry the attributes.)
* Stock (`inventory`) items have no attributes, alt text or datasheets. Product pictures are not in object storage; if the catalogue grows beyond a few thousand pictures, move them to SharePoint behind the same ids.
* No external architect access; no automated accessibility audit (checked by roles and labels in the browser run only).

## 12. Slice 5: attributes on the moodboard PDF and on quote lines

**Moodboard PDF** (architect-facing; the same for whoever exports it): each selection can now print
* its **details**: the product's attributes that are valid for its division and not empty (Furniture: room, material, finish, colour, style; D&W: series, configuration, profile finish, colour, glass; MAP: finish type, texture, colour name, colour code, application, sample available). Numeric `*_mm` sizes never print (the catalogue's printed `dimensions` is the one size shown). A finish, colour or material the board's author **chose** replaces the product's own attribute of the same meaning, so they never print side by side;
* the **caption** of its primary picture;
* the titles (and revision) of documents marked **architect**. Internal documents never reach the PDF, even for an administrator.
Details and documents are placed last and shrink to the space left, so they can never push a note off the card. D&W cards keep the "Indicative: confirmed by MADIO's estimator" line. No cost, vendor, margin or internal note is in the data handed to the renderer.

**Quote lines** (`quote_plan`; the engine still prices and the quote is still created exactly as in section 10):
* **Furniture:** material, finish and colour are added to the line description after the size and the chosen options. Room, style and numeric sizes are not (context, and a second size).
* **MAP:** finish type, texture, colour name, colour code and application are added to the description.
* **Doors & Windows:** **nothing** is added to the printed line or to `specs` (the estimator's strictly checked list). The product's catalogue details go to the quote's **internal timeline** as "Catalogue details for the estimator (reference only, not confirmed)", beside the existing estimator flag. Width and height stay empty and the line stays unpriced.
* A board's chosen variant outranks the product attribute of the same meaning, as in the PDF. A product with no attributes makes exactly the line it made before (asserted by test).
* A quote is a snapshot: later attribute changes never alter an existing quote, and a board with a live quote still returns it untouched (asserted for an approved quote).

**Not changed:** pricing, discount, tax, approval and numbering; the quote's picture (`image_url`) is still not set from a catalogue item's pictures; stock items have no attributes.

## 13. Slice 6: catalogue pictures on quote lines

- **Picking a product copies its picture.** A line picked from stock or the Virtual Catalogue (it has an `sku`) takes
  a copy of the product's picture into its own `image_url` when it is made, or when its product changes
  (`_fill_line_picture` in `normalize_quote_line`). That covers the workspace, the Quotations form, Store Walk and
  Request Quotation from a board.
  - The copy is a stored `data:` picture at most 600 px (`_quote_picture`). A picture held only as a link is not
    fetched.
- **The quotation is a snapshot.** A later picture change in the catalogue leaves it as it was made.
- **The person's choice wins.** A picture given with the line, or removed in the workspace, is respected.
- **Printing.** The PDF prints the line's own picture, so it now appears without depending on the catalogue at
  print time. Lines made before this still fall back to the product's picture.
- **Tests:** `tests/test_quote_line_pictures.py`.
