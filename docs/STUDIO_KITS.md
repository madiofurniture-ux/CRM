# Studio kits (furniture packages for a flat)

First slice of the furniture-kit marketplace idea (brainstorm, 15 Dec 2026). Internal only: no customer-facing page,
no new hosting, no picture storage change. Rules live in `backend/studio_kits.py` (pure); routes are the "Studio kits"
block of `backend/server.py`; the screen is `frontend/src/pages/StudioKits.jsx` (`/architect-studio/kits[/:id]`).

## What a kit is

A kit (`studio_kits`, one row per version) has a code (`KIT-0001`), a version, a family (the first version's code),
a name, a flat type (1BHK to Villa), a range (Value / Premium), a description, a status and a list of **slots**:

| slot field | meaning |
|---|---|
| `label`, `room` | "Master bed", "Master bedroom". Rooms decide the grouping on the quotation and the PDF. |
| `qty` | whole number 1 to 20 (three mattresses = one slot, qty 3) |
| `optional` | the piece may be left out (accent chairs, a third bed) |
| `default_sku` | the product the kit is priced with |
| `options` | up to 8 products it may be swapped for |

Products are referred to by code from the Virtual Catalogue first, then stock (`_studio_products`), never copied. A kit
is **not** a product set: sets are stock pieces that drive holds and invoices; a kit is a selling package.

Price: the pieces' MADIO prices (`mrp`, before GST) less one kit discount, typed as a % (up to 60) or as a kit price for
the default kit, which is turned into the % that reaches it, so swaps move the price the way the pieces do.

## How Salesforce and Dynamics do it, and what is taken

- **Dynamics 365 Sales, product bundles**: each component is required or optional with a quantity; an active bundle is
  not edited, it is copied to a new version. Taken: required / optional slots with quantities, Published kits locked,
  "New version" makes a Draft copy (one draft per kit), publishing it retires the older version. A quotation records
  the kit id and version it came from.
- **Salesforce Revenue Cloud (CPQ)**: a configuration screen with swap choices and a price that updates as options are
  picked. Taken: each slot's swap list and a live price card (`POST /studio/kits/{id}/price`, nothing saved).
- Not taken yet: bundle pricing rules per customer group, approval of a kit discount below the margin floor.

## Who sees what

| | build, publish, version, retire, delete a draft | read published kits | prices | cost and margin |
|---|---|---|---|---|
| landing-price holders (`view_cost`) | yes | yes (and drafts) | yes | yes |
| quotation users (`quotes` view) | no | yes | yes | never |
| other product viewers (leads, walk-ins, stock) | no | yes | no | never |

Making a quotation needs `quotes` create. Kit margin rules (`settings`, key `studio_kits`) are read by landing-price
holders and changed by an administrator who is one.
The administrator sets them in **Kit margin rules** at the top of the kits page (`GET/PUT /api/studio/kits/settings`).

The builder's product search (`GET /api/studio/kits/products?q=`, builders only) finds furniture in the Virtual
Catalogue **and** in stock (the Studio's own catalogue lists catalogue items only); stock items are tagged.
Making a quotation runs one request at a time per kit, start to finish, so a retried request waits and then gets the
finished quotation, never one still being filled.

## The margin card (landing-price holders only)

Landing cost (`cost` of the virtual item or stock item) × qty, gross margin, architect commission (OC %) and delivery
and fitting (%), both of the kit price, and the net margin %. Against the **lowest margin** (`margin_floor_pct`): blank
means "not set yet" and nothing is flagged; a piece with no landing cost makes the margin "incomplete". The target band
(default ₹5 to 7 lakh before GST, per kit override `band_min` / `band_max`) is shown to everyone who sees prices.
Cost and margin are worked out on each request and never stored on a kit or a quotation.

## Kit to quotation

`POST /studio/kits/{id}/request-quotation` with a customer record (and project) or a customer's name only, plus the
chosen swaps (`selections` {slot id: sku}) and left-out optional slots (`exclude`). Published kits only. One DRAFT
Furniture quotation through the usual engine (numbering, GST, terms): one line per slot with its real quantity,
`group` = room, the product's price as `mrp` with the kit discount as the line's `discount_pct` (no discount: the
engine prices it, `price_auto`). The quote carries `kit_id`, `kit_code`, `kit_version`, `kit_name`, `kit_selection`;
its log names swaps and left-out pieces, never cost. The same `client_request_id` returns the same quotation.
A kit holds Furniture-division products only (a quotation has one division); D&W and MAP are refused at publish.

## Kit PDF

`GET /studio/kits/{id}/pdf?prices=&selections=&exclude=`: A4, the company's Furniture letterhead logo, a navy band with
the kit's name, flat type, range, piece count and (when asked, and only for quotation users) the kit price; then room
by room: picture, piece, product, size, quantity, swap choices and line amounts. The renderer refuses a card that still
carries cost.

## Still to come (from the brainstorm)

HD pictures (Atlas free tier can't hold them; needs picture storage), a public kit page, kits from product sets,
Wardrobes / Kitchens divisions inside a kit, approval when a kit goes below the lowest margin.
