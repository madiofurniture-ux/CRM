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
