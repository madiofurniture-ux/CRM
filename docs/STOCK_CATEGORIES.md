# Stock categories and the Inventory filters

## What was wrong
- Stock was filed under too few, too broad categories, and many items sat in the wrong one: beds and dining chairs under
  "Decor", beds, centre tables and single chairs under "Sofa Sets". The go-live load also took a furniture item's category
  from the sheet's *Model no* column, so some items carry a model name there or nothing at all.
- The Inventory category filter listed whatever was typed on the items, with no counts, no "No category" choice and no
  division filter, so misfiled stock could not be found.
- There was no way to correct categories in bulk.

## Inventory filters
- **Division** (shown when the stock spans more than one), **status**, **category** and **location** narrow each other.
- The category list is that of the division chosen, each with its number of items, plus **No category (N)**.
- Filters are remembered per browser; a remembered choice that no longer exists is cleared.

## Fix categories (administrators)
Inventory → **Fix categories** lists only the items that want a look, with why:

| Why | Example |
|---|---|
| no category | blank |
| model name used as the category | category "Milano", model no "MILANO" |
| the name reads as … | "BED" filed under "Sofa Sets" |
| not in the category list | once the list has been edited in Master Data |

Each row carries a suggestion read from the item's own name (`stock_categories.suggest`). The company's own names are
kept: an item that reads as a sofa is suggested "Sofa Sets" where that is what the company calls them
(`own_name`, `_ALIASES`), and an item already under an acceptable name is not listed at all (`acceptable`). A new name
(for example "Beds") is suggested only when the company has none for it.

Rows with a suggestion come ticked. Untick or change any row, add a category of your own, then apply:
- only the items' `category` changes (stock, prices, pictures and history are untouched);
- the Stock categories list (Master Data → Lists) is brought in step: every category in use, the standard furniture
  ones on offer, and categories no item uses any more dropped.

Suggestions come from names, so read the list before applying: a figurine called "Boy & Girl on Bench" reads as a
bench. Running it again lists only what still wants a look.

New items proposed by Receive goods and Add from vendor document use the same reading when nothing on the list matches.

## Where
`backend/stock_categories.py` (pure), `GET /api/inventory/categories/review`, `POST /api/inventory/categories/apply`
(admin; `server.py` "Stock categories"), `frontend/src/components/stock/StockCategoriesDialog.jsx`, filters in
`pages/Inventory.jsx`. Tests: `backend/tests/test_stock_categories.py`, `StockCategoriesDialog.test.jsx`.

## Items with no category

- The dialog has three views: **With a suggestion**, **No category**, **All**. It opens on No category when nothing
  has a suggestion.
- An item with no category whose name says nothing (a model name, a vendor's own wording) is suggested the category
  most of the **same vendor's** filed stock is under (at least 3 filed items, 60% agreeing; `basis: "vendor"`).
- **Put all shown into …** gives every row in the current view one category in a single step; single rows can
  still be changed before applying.
- An item whose suggestion is the category it already has is no longer listed, so a second run does not show the
  same rows again and report "0 items moved".

## Adding a category

A category missing from the list can be added right where stock is added: on the stock item form and the phone quick add,
the Category list ends with **+ New category…** for anyone whose Role may add or edit stock. Type the name, press Add, and
the item takes it at once.

- **Per division.** Each division has its own list (settings `stock_categories.by_division`, keyed by
  `stock_categories.division_key`: `furniture`, `map`, `d&w`, …). A division with no saved list offers the categories its
  stock already uses plus the standard ones for it (the furniture set; MAP and D&W one each). The first category added
  there saves that list, so nothing offered before goes away.
- **One spelling.** A name already on the list, or a standard one, in any case, keeps that spelling ("recliners" →
  Recliners). A name needs at least one letter.
- **Saving an item.** The company list in Master Data still decides what a save accepts, plus every division's list and
  the standard categories (`_check_picklists`). Anything else is refused as before.
- **Routes.** `GET /stock-categories?division=` (the list and `can_add`; stock view, add or edit grant),
  `POST /stock-categories` `{name, division}` (stock add or edit grant; audited `stock_category_added`). Screen:
  `components/stock/CategoryPicker.jsx`.
- **Compared.** Salesforce keeps Product Family to an admin-edited picklist. Dynamics 365 (Business Central item
  categories, Sales product families) lets the person filling the item create a category from its lookup. We follow
  Dynamics, kept per division; the admin still tidies names in Inventory → Fix categories. Categories carry no prices, so
  landing price and cash parts are not touched.

## Managing categories

Inventory → **Categories** (anyone who may edit stock): one division at a time, every category on its list or carried
by its stock, with how many items carry each.

- **Rename**: the category and its items move together, in that division only. Renaming onto a category that already
  exists **merges** them (a typo like "Sofaa" into "Sofas", a double like "Sofa" and "Sofas"). `POST
  /stock-categories/rename` {division, name, to}; audited (`stock_category_renamed`, with how many items moved).
- **Add** a category to the division's list (same as "+ New category" on the stock form).
- **Remove** a category from the list: only one no item carries (`POST /stock-categories/remove`, 409 otherwise:
  rename it into another first), so no item points at a category that isn't offered.
- The foot of the dialog counts the division's items with no category; the "No category" filter finds them.
- `GET /stock-categories/manage?division=` lists the rows. Items with no division count as Furniture here.
- Salesforce: renaming a picklist value can replace it on the records; Dynamics 365: renaming the category record
  renames it everywhere its items point. Both move the items, and so does this. The admin's Fix categories (wrong or
  missing categories, with suggestions) stays as it is.
