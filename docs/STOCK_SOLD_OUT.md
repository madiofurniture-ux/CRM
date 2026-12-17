# Stock: sold out, "not updated" and the item record page

Showroom pieces are often sold without the CRM being told, so the Inventory list keeps showing them. This adds a
Salesforce-style way to find and close those out.

## Finding the ones nobody has touched

Inventory → **Not updated in N+ days** (30 / 60 / 90 / 180 / 365) narrows the list to items that still show stock
(qty > 0, not Sold / Missing) and that nobody has touched for that long: `GET /inventory/not-updated?days=N`
(`stock_sold_out.not_updated`). "Touched" is the latest of the item's `created_at`, `updated_at` and its latest stock
movement (a sale, receipt, count, reservation). A Tally refresh does not count. An item with no date at all is listed
first. Each card / row shows how long it has been.

## Marking sold out

- **List view selection**: tick items (checkbox on each card and row, "select all listed" in the table header); a bar
  shows "N selected · Mark sold out · Price tags · Clear".
- **One item**: the edit form and the item's record page have **Mark sold out**.

The dialog first asks the server what will happen (`POST /inventory/sold-out/preview`, nothing saved): which items go
to 0 and which are left alone (already sold out, or **held by an open sales order** — deliver or release that first,
or the order would be promised stock that is gone). Pick a reason (`stock_sold_out.REASONS`) and an optional note.

**Only some pieces sold.** Each item in the dialog has a "Sold" number that starts at all of it. Lower it when only
some went ("2 of 5"): the request carries `quantities` {id: pieces}, and that item loses just those pieces (one
Adjustment for −pieces, `places` trimmed to what is left, `lc.trim_places`), keeps its status and stays on sale.
An item held by an open sales order can have its free pieces (on hand − held) marked this way; asking for more
than are free is refused for that item. More than is on hand counts as all of it; 0 skips it.

`POST /inventory/sold-out` (inventory **edit** grant), taking turns with other stock saves in the company
(`_STOCK_MOVE_LOCKS`):

- one **Adjustment** per item to the stock ledger for −qty (`reason: "Marked sold out: …"`, `sold_out_run`), so
  on-hand stays the sum of the ledger;
- the item: `qty 0`, `status "Sold"`, `places []`, `sold_out_at / _by / _reason`;
- an activity entry per item; the batch is kept in `stock_sold_out_runs` (tenant collection).

**Undo** (the toast's button, `POST /inventory/sold-out/{run_id}/undo`, once — 409 after): each item still at 0 / Sold
(or, for a part sale, still at the quantity it left, kept as `left` on the run) gets its pieces back through the
ledger and its old status and places; an item changed since (stock came in or went out, status set by hand) is left
alone and listed.

When stock comes back to a Sold item (a receipt, a return), `_bump_item_qty` puts it back to **In Stock**.

## Hidden from the stock list

Sold-out items are left out of the Inventory list (owner, Dec 17 2026: "hide sold out options from stock"). Sold out =
no pieces on hand (`qty` 0 or less) or status Sold (marked sold out, or every piece held by orders); vendor-catalogue
items (`virtual`) are never stock, so never hidden. Each visit opens with them hidden; **Show sold out (N)** beside the
filters brings them back, Clear filters hides them again, and choosing the Sold status or the Low stock filter shows them
too. A list where everything is sold out says so with a "Show sold out items" link. Only the list's view changes: the
item, its stock and its record page are untouched, and quotation / product pickers are not changed by this.

Salesforce and Dynamics 365 do the same with list views: the everyday view leaves out what has nothing on hand or is
inactive, another view shows everything, and the record itself is never removed. Frontend only (`isSoldOut` in
`pages/Inventory.jsx`); the server still sends every item.

## Item record page

`/inventory/:id` (`pages/InventoryItemPage.jsx`, shared `RecordPage` layout), from the item name in the list / grid or
**Open** on the edit form. `GET /inventory/{id}/context`:

- highlights: Status, On hand, Held by orders, Free to sell, MRP, landing cost (cost viewers only), Last touched;
- banners: when and why it was marked sold out, or "nobody has touched this in N days";
- tabs: Details, Stock movements (newest first, latest 200), Pictures (`StockPictures`);
- side: orders holding it (net reservations by sale), where it is (main location + places).

Edit opens the Inventory form (`/inventory?edit=<id>`).

Tests: `backend/tests/test_stock_sold_out.py`, `frontend/src/pages/Inventory.test.jsx`,
`frontend/src/components/stock/SoldOutDialog.test.jsx`.
