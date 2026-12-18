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

## Flat combos (ready-made 2BHK / 3BHK kits)

Asked by Jags on 16 Dec 2026: combos MADIO can offer builders, architects and interior designers, about ₹5 to 6 lakh,
thin margin, for volume, built from one supplier's collection (Living Concepts first). Rules: `backend/studio_combos.py`
(pure); routes `GET /api/studio/kits/templates` and `POST /api/studio/kits/from-template` (landing-price holders only);
the screen is **Make a ready flat combo** at the top of the kits page.

| template | pieces |
|---|---|
| 2BHK | 3-seater sofa, 2-seater sofa, accent chair (optional), dining set (6 seater), king bed, queen bed |
| 3BHK | 3-seater sofa, 2-seater sofa, accent chairs × 2 (optional), dining set (6 seater), king bed, two queen beds |

- **Sofa style**: static or recliner. The default sofas follow it; every sofa's swap choices hold both styles, so a
  partner can swap a static sofa for a recliner and see the price move.
- **Collection**: one supplier's catalogue in the Virtual Catalogue (`virtual_items.vendor_id`, listed by vendor code,
  the name only to people who may see supplier names) or *All furniture* (catalogue and stock). Swap choices come from
  the same collection only.
- **What a product is** comes from MADIO's own name, category and subtitle (`classify`): sofa (seats, recliner, 3+2
  set), bed (king / queen / size unknown), dining set (not a dining chair, bench or sideboard), accent chair (wing,
  lounge, arm chair, a 1-seater recliner). Anything else is not used.
- **Price**: MADIO's selling price (`mrp`, before GST); landing cost is never read by the fill. The defaults are chosen
  so the combo (optional pieces left out) lands as near the middle of its band as the collection allows; the band is
  saved on the kit (`band_min` / `band_max`, default ₹5,00,000 to ₹6,00,000 before GST, `COMBO_BAND`). Accent chairs
  come from the lower third of the collection's prices.
- **Swap choices**: up to 8 per piece, the same kind of piece, nearest in price first (sofas: same seats first).
- **Gaps are named, not invented**: a piece the collection has nothing for is left out and named in the reply's
  `fill.gaps` (shown on the kit as "Check these before you publish"); near fits (no recliner, bed of unknown size, a 3+2
  set taking the 2-seater's place) are named in `fill.notes`.
- A combo is an ordinary Draft kit (`combo` {template, sofa_style, collection} kept on it, builders only): edit,
  publish, version, quote and print it as any kit.

Partners' side (prices, never cost): the kits list shows each kit's price before GST and whether it is in its band,
with a flat-type filter; every swap choice in the configurator shows what it adds or takes off and the kit price after
it, and says when the kit would go above or below its band (`card.swaps`, `studio_combos.swap_effects`).

How the big CRMs do it: Salesforce CPQ guided selling (a few answers choose the bundle) and option filters (an option
limited to a family of products) -> flat type + sofa style + collection, swaps limited to the same kind and collection;
Dynamics 365 product families -> the collection.

To fill combos from Living Concepts: add the vendor (Master Data → Vendors & Applicators, Supplier, Furniture), import
its catalogue (Virtual Catalogue → Import vendor catalogue, division Furniture, markup), review and add the products,
then Make a ready flat combo with that collection.

### Combos that build themselves

Jags, 16 Dec 2026: "it does build automatically . It should also consider the LC collection I shared . Vendor
registration name for LC is Kraft international VE36".

- The CRM keeps four Draft combos ready (`scombos.AUTO_PLANS`): 2BHK and 3BHK, each with static or recliner sofas,
  marked `combo.auto` with `combo.plan`.
- Pieces come from the preferred collection first: the one an admin chose (`settings.studio_kits.combo_collection`;
  `"none"` = no preference), else the vendor `scombos.match_collection` finds by code or name ("VE36", "kraft").
  The collection fills a piece when one of its products fits as well as anything else does; otherwise the rest of
  the furniture (Virtual Catalogue and stock) fills it, said in the combo's notes. Swap choices list it first.
- Rebuilt when a landing-price holder opens the kit list and the last build is over 30 minutes old and the catalogue
  (skus, prices, names) has changed (`scombos.fingerprint`); after a vendor catalogue is added; and on "Rebuild now"
  (`POST /studio/kits/auto-combos`, admin may pass `collection`). State in `settings.studio_combos_state`.
- A combo someone edited (revision moved past `combo.auto_revision`), published or retired is theirs and is never
  touched again; a new version of a combo is not marked auto. A deleted auto draft comes back on the next build.
- Sales people never trigger a build and see only published kits, at selling prices.

### Combo board (pictures first)

`/architect-studio/kits/:id/board` (ComboBoard.jsx), for kit builders (landing-price holders) and Draft kits only.
A new kit, a combo made from a template and the kit page's "Edit on the picture board" all open it.

* Each piece is a card with its HD picture (the product's own stored pictures, up to 1000 px, from
  `GET /studio/products/{sku}`; tap for every picture large), its price × quantity, a quantity stepper, Optional,
  its room, and its swap choices as small pictures (star = make it the main pick, × = remove, + = add more).
* "Change", "Add to <room>" and "+" open the picture catalogue, `GET /studio/kits/browse`: furniture from the
  Virtual Catalogue and stock, filtered by kind of piece (sofa, recliner, bed, dining set, accent chair, other, read
  by `studio_combos.classify` from MADIO's own name and category), collection (a supplier's catalogue shown by its
  vendor code, or Stock) and a search, ordered by nearest price to the piece being changed (`like` / `near`) or by
  price. Each card shows its price difference from the current piece. Selling price only; no landing cost or
  supplier name is read for the reply.
* Every change is saved as it is made (about 0.7 s later, guarded by the kit's revision; a change made during a save
  follows it). The board makes its own slot ids, so pieces keep them across saves. The top bar shows the price
  against the band and the net margin as the server works them out.
* Changing a combo that builds itself makes it the builder's: it is no longer rebuilt (said on the board).
* "Upload a vendor catalogue" (board and the Combos panel) opens Virtual Catalogue's import
  (`/virtual-catalogue?import=1`); combos rebuild after a vendor catalogue is added.
* Kit cards on the list carry up to four cover pictures (`cover`, the default pieces' thumbnails), and the kit page
  shows swap choices as pictures.

How the big CRMs do it: Salesforce CPQ's configurator lists a bundle's options by feature with a running total, and
pictures come only through custom Lightning work; Dynamics 365 product bundles are lists with no picture view. The
board takes CPQ's feature-by-feature build with a live total, and puts the product pictures first because builders,
architects and designers choose furniture by look.

## Still to come (from the brainstorm)

HD pictures (Atlas free tier can't hold them; needs picture storage), a public kit page, kits from product sets,
Wardrobes / Kitchens divisions inside a kit, approval when a kit goes below the lowest margin.
