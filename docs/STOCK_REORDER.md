# Reorder levels and the low-stock list

A stock item can be **watched**: give it a **Reorder level** (and, optionally, a **Reorder qty**) on the Inventory
item form. Blank = not watched (every item until someone sets one).

## When an item is low
An item is low when what is **free to sell** is at or below its reorder level:

    free to sell = on hand (qty) − reserved by confirmed sales orders

(the same figure the quotation stock check uses, `_stock_positions`). Items marked **Sold** or **Missing** are never
listed. "Out" means nothing is free to sell.

**To order** = the item's reorder qty, else enough to bring it back up to the level (at least one).

## Where it shows
- Inventory: a red **Low stock (N · M out)** button next to the filters; pressing it lists only those items. Each low
  item shows "Reorder N" under its quantity (grid and list).
- API: `GET /api/inventory/low-stock` (inventory view grant) → `{rows, count, out}`; rows carry on hand, reserved,
  free, level, reorder qty and to order, lowest first.

Not yet built: a daily alert (Daily Planner / WhatsApp) and "make a purchase order from the low-stock list".

## Where
`lifecycle.low_stock` (rule, pure), `inventory_low_stock` in `server.py`, `reorder_level` / `reorder_qty` on
`InventoryBase` (`models.py`, never negative), `pages/Inventory.jsx`.
Tests: `backend/tests/test_stock_reorder_and_qr.py`, `pages/Inventory.test.jsx`.
