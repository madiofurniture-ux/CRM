# One item in several places

A stock item can be in more than one place: 6 dining chairs, 2 on display, 2 on the floor, the rest in the godown.

- **Inventory → the item → "Not all in one place?"**: *Add a place* and say how many are there. The item's own
  **Location** holds *the rest*, quantity minus the pieces kept elsewhere, so 6 chairs with 2 + 2 elsewhere leave 2 at
  the Location. The form shows the sum as you type and refuses places that add up to more than the quantity.
- **Stored as** `inventory.places` = `[{location, qty}]` (`lifecycle.clean_places`): places are spelt as floors are
  (`normalize_location`), one place named twice is added up, a blank place, a zero quantity and a piece at the main
  Location (that is just "the rest") are dropped, at most 12 places. The server checks it on every save.
- **The quantity stays the stock of record.** Sales, issues and receipts still change `qty` through the ledger.
  When stock falls below what the other places hold, the main Location's rest goes first, then pieces from the end of
  the list (`lifecycle.trim_places`, in `_bump_item_qty`), so places never add up to more than is in stock. Typing a
  smaller quantity on the item without touching its places does the same. A receipt adds to the main Location.
- **Where it shows:** Inventory cards and rows list each place with its quantity (`2 × Central Warehouse · 2 ×
  Showroom Display …`); the location filter matches every place an item is in. Store Walk and the quotation product
  picker find an item on each floor it stands on (`lookup?floor=`, the floor chips come from every place) and show
  "2 Ground Floor · 2 1st Floor · 2 Warehouse" on the card. Stock value by location (Inventory analytics) counts
  the quantity at each place.
- **Stock counts by place** (docs/STOCK_FLOW.md "Stock counts"): a count for one floor or place lists every item that has
  something there, an item kept in several places counted *at that place* (the line carries `place`; `system_qty` is the
  quantity at it, not the whole stock). Approving posts the difference as an Adjustment and moves that place's piece
  and the total together (`lifecycle.move_piece`): found 1 of the 2 listed on the Ground Floor, and the Ground Floor
  piece becomes 1 and the total falls by 1, with nothing trimmed off another place. At the main Location the rest
  follows the total. A piece that reaches 0 goes; a place found with stock not listed before is added. A count of
  "Everywhere", and any item that is not split, counts the whole item as before. One open count per item still
  applies, so two floors of the same chair are counted one after the other.
- Items with no split behave exactly as before.
- Not the Stock Ledger's `warehouse` field: that records which warehouse a movement was in (`Transfer` rows).
