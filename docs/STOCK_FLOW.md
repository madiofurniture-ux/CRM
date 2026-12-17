# Stock reception and delivery, step by step

Receiving goods from vendors and delivering them to customers are run as workflows. Each step hands a task to
the person responsible, on the right day. The task ticks itself off when the next step is done. Both jobs show on
the Work Scheduler and on each person's Daily Planner.

## Who does it

On **Stock & Purchasing → Goods Receipts**, an admin sets **Who handles stock**:

- **Receives goods at the store**: given every new goods receipt.
- **Takes deliveries to customers**: given every new delivery challan.

Saved in `settings` key `stock_flow` (`receiver`, `delivery_person`) via `GET/PUT /api/stock-flow/settings`; the PUT
is admin-only. A record can name someone else:

- the goods receipt's **Change** button;
- a challan's **Our person delivering it**.

Without a setting:

- a goods receipt goes to the PO's raiser;
- a challan goes to the order's salesperson.

## Goods receipt (`goods_receipts`, workflow entity `goods_receipt`)

**When it is made.** A purchase order gets one goods receipt when it is issued (and approved, when approval is
needed). This happens on the PO's create/update, approval and receive (`_sync_grn`). Issued POs from before this
existed get one quietly the first time the list or scheduler is opened (`_backfill_grns`), with no tasks for old
orders.

**What it shows.** No prices or vendor name: number `GRN-…` (from the PO number), PO number, items text
("3 items, 12 pcs"), received progress, expected date, store person, check note.

**The steps:**

| Stage | How it gets there | Starter task (for the store person) |
|---|---|---|
| Expected | PO issued | "Receive goods: PO-… (items)", due on the PO's expected date |
| Arrived | **Goods arrived** button | "Check PO-… against the order (count, damage)", due today |
| Checked | **Checked** button (with an optional note of what's wrong) | "Put PO-… into stock (Receive goods)", due today |
| Received | **Receive goods** has put every line into stock | none; all step tasks are done |
| Cancelled | the PO is cancelled | none; open step tasks are done |

**Rules for moving it:**

- Only forward moves are allowed (`stock_flow.can_move`).
- *Received* only comes from Receive goods. Receiving part of the order leaves the receipt where it is.
- Moves are guarded against two people at once (409).
- **Change** moves the store person or the expected date, and the open step tasks follow.

**Routes:**

- `GET /api/goods-receipts?status=open|all` (inventory view)
- `PUT /api/goods-receipts/{id}` (inventory edit)
- `POST /api/goods-receipts/{id}/stage` `{stage: Arrived|Checked, note}` (inventory edit)

## Delivery (`delivery_challans`, workflow entity `delivery_challan`)

The challan's own statuses (docs/DELIVERY_CHALLANS.md): **Draft → Dispatched → Delivered**, or **Cancelled**.

| Stage | Starter task (for `delivery_by`) |
|---|---|
| Draft (challan made) | "Pack and load DC-… for {customer}", due on the challan date |
| Dispatched | "Deliver DC-… to {customer} and bring back the signed copy", due on the challan date |
| Delivered / Cancelled | none; open step tasks are done |

A challan carries `delivery_by`, set on the form or the delivery person by default. Changing it moves the open
tasks; changing a draft's date moves its "pack and load" task. When a company enforces its workflow, dispatch and
delivery also pass its gates (`validate_stage`).

## The workflow engine parts (Admin → Workflows)

Goods Receipts and Delivery Challans are listed with the other record types:

- **Stages:** the stage list is fixed (`tenancy.LOCKED_STAGES`), but each stage's settings can be edited.
- **Starter automations** (`tenancy.DEFAULT_RULES`): shown and used until the company saves its own. Saving an
  empty list switches them off.
- **Due date counted from a date on the record** (`due_from`, e.g. `expected_date`, the challan `date`):
  - any create-task action can use it, for any record type with a date field;
  - the options come from `workflow_rules.date_fields`;
  - the builder offers it as "from the record's …".
- **Step tasks close themselves** (`workflow_rules.STEP_TASK_ENTITIES`):
  - tasks made by these automations carry `workflow_stage`;
  - when the record moves to another stage, its open Workflow tasks from other stages are completed;
  - other record types keep their tasks as before.

## The stock ledger is the record of every change (2026-10-23)

Every change to an item's stock is a row in `stock_movements`, written by one pathway, `_post_stock_move`. That
pathway numbers it, links its order / invoice / PO / project and customer, stamps the company and financial year,
and updates the item's `qty` with `$inc`. Callers include receipts, sale reservations, invoice issues and returns,
goods received on a PO, "Accept Tally qty" and the Stock Ledger form.

- **Quantity typed on the item** (Inventory edit, `PUT /inventory/{id}`): the save still sets the quantity, as it
  always did. Then `make_crud`'s `after_update` hook (`_inventory_qty_to_ledger`) writes an **Adjustment** for the
  difference, with the reason "Quantity edited on the item: 10 → 4" and who did it.
  - It is recorded through `_post_stock_move(..., apply_qty=False)`, so the stock is not moved a second time.
  - Saves that leave the quantity alone write nothing, and a renamed item records the change under its new code.
- **A movement sent twice** (`POST /stock-movements`): the Stock Ledger form sends one `request_id` per opened form
  (`lib/requestId.js`) and keeps it on a retry. The same id returns the movement already recorded.
  - The check and the save take turns within the company (`_STOCK_MOVE_LOCKS`, as quote conversion's
    `_ORDER_LOCKS`), so two copies arriving together are recorded once.
  - Without an id, every save counts, as before. Ids are matched within the company only.
- **Stock counts** (below) correct the stock with Adjustments through this same pathway.

Known limits:

- An item's opening stock (created with a quantity, or loaded by go-live) has no movement of its own.
- Movement numbers are worked out from the existing ones, so two saved at the same moment can share a number. That
  affects the number only, never the quantity.

Tests: `backend/tests/test_stock_ledger_integrity.py`.

## Sold when the order holds every piece (2026-11-29)

When a quotation becomes a sales order (Convert to sale, or Approve on a discounted quote) each stock line is held for
the order (a `Reservation` movement, as before). Then `_sync_sold_by_orders` looks at each item: if sales orders now
hold **every piece on hand** (free to sell ≤ 0) and the item was In Stock / Display / Reserved, its status becomes
**Sold**, with `sold_by_orders: true`, `status_before_sold` and `sold_by_orders_at` beside it, and a line on the item's
history ("Sold on SO-…"). The quantity does not change: the issued invoice still takes the stock out, once.

- Pieces left over (10 on hand, 3 on the order) keep the item In Stock; the record page shows 3 held, 7 free.
- Two orders that together hold everything mark it Sold.
- Products not in stock (virtual / made to order) and items marked Missing are left alone.
- Back on sale: when pieces are free again (order cancelled or deleted, an invoice cancelled so the pieces return,
  new stock received) the item goes back to the status it had (`status_before_sold`, e.g. Display). `_bump_item_qty`
  now puts a Sold item back on sale only when it has free pieces, so an invoice for part of an order leaves it Sold.
- Record page: a banner names the orders holding the pieces (`item-sold-by-orders-banner`).

Tests: `tests/test_sold_on_conversion.py`.

## Never more than is free (2026-12-17)

A stock item can't be put on a quotation, an order or an issued invoice for more pieces than are free to sell.
**Free** = on hand − what confirmed orders hold (Reservation moves). The same item on several lines counts together,
and a product set counts as its pieces.

| Where | What happens |
|---|---|
| Quotation line (workspace, quote-lines API) | Refused (409) when a sku's quantity goes up past what is free. An older line already short can still be edited as long as its quantity doesn't go up. |
| Quotations form, Store Walk | Checked before anything is written; the screen stops the save first and names the lines. |
| Furniture kit → draft quotation | Not checked while drafting (a proposal); checked when it becomes an order. |
| Clearance combo → quotation | Already refused when its pieces aren't free (unchanged). |
| Convert quotation → sales order | Every stock line checked; refused if stock was sold since the quotation. |
| Amend order | Free + what this order already holds; only skus whose quantity goes up. |
| Invoice issued (Sent / Paid) | Free + what its order holds, and no more than the pieces at the invoice's site (its own, else its order's, else the default) when the company has more than one site. Drafts aren't checked. |
| Delivery challan | Moves no stock and can't go past the ordered quantity (unchanged). |

Never checked: lines bought for the order (`custom_requisition`, `catalog_specification`), MAP and D&W lines without a
behavior, Virtual Catalogue (MV) items and lines typed by hand. To quote more than is free, put the extra pieces on a
separate line typed by hand: it is ordered from the vendor.

How others do it: Dynamics 365 Supply Chain stops issuing or invoicing past on-hand when an item's model group has
"Physical negative inventory" off, and reserves on sales lines; Business Central has "Prevent Negative Inventory" (blocks
posting) and a "Stockout Warning" on line entry; Salesforce has no stock in core, and Omnichannel Inventory / Commerce
won't let a cart take more than available-to-order. MADIO blocks at the first step (the quotation) as well as at posting,
because a quotation is shown to the customer as available stock.

Code: `lc.stock_over` (pure), `server._stock_wanted`, `_stock_shortfalls`, `_stock_short_text`, `_check_form_lines_stock`;
screens `StockSplit`, `lib/useStockCheck.js` (`toOrderNames`, `overStockMessage`). Tests: `tests/test_stock_no_oversell.py`.

## Stock counts (`stock_counts`, workflow entity `stock_count`, 2026-10-23)

> An item kept in several places is counted at the place being counted: see docs/STOCK_PLACES.md.

Checking the shelves against the CRM, and correcting the CRM only once someone else approves it.
`backend/stock_counts.py` + the "Stock counts" block in `server.py`; screen `frontend/src/pages/StockCounts.jsx`
(menu: Stock & Purchasing → Stock Counts, rides the inventory grant).

Steps (locked, like a goods receipt): **Draft** (counting) → **Counted** (sent for approval) → **Approved** or
**Rejected**, or **Cancelled** while open. A Counted sheet can go back to Draft for a recount.

- **Making a sheet** (`POST /stock-counts`, inventory edit): the items on one floor (`location`), in one
  `category`, of one `division`, or the `inventory_ids` picked; at most 2000 items. A floor matches however it was
  typed ("GROUND FLOOR" = "Ground Floor", as Store Walk reads it). Numbered `SC/26-27/0001` per company and
  financial year. `request_id` makes a resend return the same sheet.
  - An item is on one open count at a time. Items already on another open count are left out and listed in
    `skipped`. Counted on two sheets, an item would be corrected twice.
- **Counting** (`PUT /stock-counts/{id}/lines`, inventory edit, Draft only): `[{inventory_id, counted_qty, note}]`.
  - Each count remembers the item's stock at that moment (`system_qty`) and who counted it.
  - Saving the same number again keeps the first snapshot. A different number takes a new one. A blank clears
    the line.
  - Whole numbers, 0 or more.
  - Items found that weren't on the sheet can be added (by `inventory_id` or `sku`). `remove: true` takes a line off.
  - Saves take turns within the company, so two people counting one sheet keep each other's lines.
- **Approving** (`POST /stock-counts/{id}/stage` with `stage: Approved`):
  - It takes inventory **approve**, from someone who neither counted a line nor sent the sheet in. An administrator
    may approve their own; that is marked `self_approved`.
  - Each counted line's difference, counted − `system_qty`, is posted as an **Adjustment** through
    `_post_stock_move`, with `stock_count_id`, `source_doc` = the count number, and the reason "Stock count …:
    counted 8, the CRM showed 10". Stock sold or received between the count and the approval stands.
  - Lines not counted are left alone.
  - The move is compare-and-set (409 on a race), and approving happens once. Re-running the posting never
    posts a line twice. The count keeps `adjustments` (movement numbers).
- **Rejecting** takes the same right and a reason (`reject_reason`), and posts nothing.
- **Values:** `GET /stock-counts/{id}` adds each line's landing `cost` and `difference_value` (and the total) only
  for people who may see landing prices.
- **Tasks** (starter rules, `tenancy.DEFAULT_RULES`): a new count gives the counter "Count the stock: …"; sending it
  in gives the approver "Approve stock count …" (High). Each closes itself at the next step.
  - The approver is the count's `approver`, by default the stock_flow setting `count_approver` (set by an admin on
    the Stock Counts screen). A rule's "for the approver it names" (`assign_to: "approver"`, `wf.task_for`) falls
    back to the owner when nobody is named.
  - Changing the counter or approver on an open count moves their open task.
- Every step is in the record's activity log and stage history. Workflow rules and Flows can hang off the steps
  (Admin → Workflows → Stock Counts).
- **The screen:** list (Open / All), New count (floor and category from the Store Walk facets, who counts, who
  approves), and the count sheet: one box per item, saved when the box is left (Enter moves on), "Not counted yet"
  filter and search, "Add an item found", Send for approval, Back to counting, Cancel. The approver sees the list of
  differences before approving, and Reject asks why. The counter can't approve or reject (the buttons aren't shown;
  the server refuses anyway). Landing values show only for people who may see landing prices.
- **Not done:** a count can't be reopened once approved (correct it with a new count). Counting is not blind: the
  counter sees the CRM's number after typing theirs (they can see stock on the Stock screen anyway).

Tests: `backend/tests/test_stock_counts.py`.

## Where it shows

- **Work Scheduler** (docs/WORK_SCHEDULER.md):
  - a **Goods in & out** lane on the day and week boards: in = teal, out = orange, with the person and status;
  - late ones (open, date passed) show on today, marked late;
  - goods receipts need the inventory view grant; challans need sales view (and the sales scope);
  - team / own boards show only their people's.
- **Daily Planner:** "Goods to receive and deliver" for the signed-in person, plus their step tasks in the day.

## Where things live

- Pure helpers: `backend/stock_flow.py`.
- Routes: the "Stock reception: goods receipts" block in `backend/server.py` (before the purchase-orders CRUD).
- Challan hooks: the "Delivery challans" block.
- Stock lane: `_schedule_stock`.
- Screen: `frontend/src/pages/GoodsReceipts.jsx` (menu: Stock & Purchasing → Goods Receipts, rides the inventory
  grant). It reuses `components/purchasing/ReceiveGoodsDialog.jsx`.
- Tests: `backend/tests/test_stock_flow.py`.

## Editing or deleting a purchase order after goods arrive
What has arrived (`received_qty`, one count per line position) is written only by Receive goods (and by the server's own
order sheet and invoice paths); an edit never sends it. An edit can add lines at the end (they start at 0) and fix a line's
wording in place, but a received line can't be removed, moved or have its quantity cut below what arrived (409). A PO that
goods were received against, or that has a vendor payment (not Cancelled) or a cash-out entry (not Rejected or Cancelled), can't be
deleted (409): cancel it instead. This follows Dynamics 365 Business Central, where a received purchase line can't be
deleted and posted documents stay in the books.
