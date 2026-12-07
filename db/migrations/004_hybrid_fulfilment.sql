-- 004 Hybrid quotations, automatic vendor POs, GRN and vendor payments (docs/HYBRID_FULFILMENT.md)
--
-- The CRM's system of record is MongoDB (backend/server.py), like the contracts before this one: this file is the
-- relational shape of what the backend creates, so a SQL port (or a reporting warehouse) builds the same thing.
-- The live database needs no migration run:
--   * collections are created on first write; their unique indexes at start-up (server.startup / ensure_indexes,
--     and INTEGRITY_INDEXES for purchase_orders.auto_key and fulfilment_outbox.open_key, checked on Admin → Integrity);
--   * every new collection is in tenancy.TENANT_COLLECTIONS, so each read goes through tenancy.scope and each write
--     through tenancy.stamp (tenant_id from the signed-in user, never from the request);
--   * lines saved before this change have no `behavior`: it is worked out when read (fulfilment.default_behavior):
--     a stock code or product set -> stocked_furniture, a D&W / MAP line -> catalog_specification, anything else ->
--     custom_requisition. Orders confirmed before it raise no POs by themselves (their lines carry no vendor); their
--     order lines (sales_order_items) are made the first time the order is opened or saved.

-- Product behaviour on catalogue items and quotation / order lines.
CREATE TYPE product_behavior AS ENUM ('stocked_furniture', 'catalog_specification', 'custom_requisition');

ALTER TABLE quote_lines
  ADD COLUMN behavior   product_behavior NULL,            -- NULL = default (see above)
  ADD COLUMN vendor_id  varchar(64) NULL REFERENCES vendors (id),   -- cost viewers only (QUOTE_LINE_COST_FIELDS)
  ADD COLUMN sac        varchar(10) NULL;                 -- services (application, installation); goods keep hsn
-- quote_lines.cost_rate (existing) is the agreed cost; margin = rate - cost (fulfilment.margin)

ALTER TABLE sales
  ADD COLUMN fulfilment_status varchar(24) NULL           -- awaiting_procurement | partially_ready |
    CHECK (fulfilment_status IN ('', 'awaiting_procurement', 'partially_ready', 'ready_for_dispatch',
                                 'dispatched', 'installed'));                   -- server-owned roll-up

-- One row per sales order line (Salesforce OrderItem / D365 sales line): type and fulfilment state.
CREATE TABLE sales_order_items (
  id                  varchar(64) PRIMARY KEY,
  tenant_id           varchar(64) NOT NULL,
  sale_id             varchar(64) NOT NULL REFERENCES sales (id),
  line_id             varchar(128) NOT NULL,              -- the quotation line it came from, else "<sale>:<position>"
  position            int NOT NULL,
  division            varchar(40),
  customer_id         varchar(64), project_id varchar(64), quote_id varchar(64),
  description         text, sku varchar(64), qty numeric(14,3) NOT NULL, unit varchar(20),
  behavior            product_behavior NOT NULL,
  specs               jsonb,                              -- catalog_specification: finish, size, glazing, profile ...
  vendor_id           varchar(64) REFERENCES vendors (id),
  unit_cost           numeric(14,2),                      -- agreed cost per unit (before GST)
  sell_unit_price     numeric(14,2), sell_amount numeric(14,2),
  hsn                 varchar(10), sac varchar(10),
  status              varchar(24) NOT NULL                -- awaiting_stock | needs_vendor | pending_vendor |
    CHECK (status IN ('', 'awaiting_stock', 'needs_vendor', 'pending_vendor', 'ready_for_dispatch',
                      'dispatched', 'installed', 'cancelled')),
  reserved_qty        numeric(14,3) DEFAULT 0,            -- stocked: covered by what the order holds / was invoiced
  purchase_order_id   varchar(64) REFERENCES purchase_orders (id),
  po_no               varchar(40), po_line_index int,
  po_claim            varchar(64),                        -- set in one write before the PO is made (idempotency)
  ordered_qty         numeric(14,3) DEFAULT 0, received_qty numeric(14,3) DEFAULT 0,
  actual_unit_cost    numeric(14,2) DEFAULT 0,            -- from goods receipts, averaged
  vendor_invoice_nos  text[],
  planned_margin      numeric(14,2), actual_margin numeric(14,2), margin_variance numeric(14,2),
  self_supplied       boolean DEFAULT false,              -- own team / own materials, no PO
  changed_after_po    boolean DEFAULT false, removed_from_order boolean DEFAULT false,
  created_at timestamptz NOT NULL, updated_at timestamptz,
  UNIQUE (tenant_id, sale_id, line_id)
);
CREATE INDEX sales_order_items_po ON sales_order_items (tenant_id, purchase_order_id);

-- purchase_orders (existing): raised automatically per order and vendor.
ALTER TABLE purchase_orders
  ADD COLUMN auto_generated boolean DEFAULT false,
  ADD COLUMN auto_key       varchar(200) NULL;            -- "<sale>|<vendor>|<claim>"
CREATE UNIQUE INDEX uniq_tenant_auto_key ON purchase_orders (tenant_id, auto_key) WHERE auto_key > '';
-- purchase_orders.sale_id (existing) is the Sales_Order_ID.

-- purchase_order_items: embedded as purchase_orders.line_items in MongoDB; relationally:
CREATE TABLE purchase_order_items (
  purchase_order_id    varchar(64) NOT NULL REFERENCES purchase_orders (id),
  tenant_id            varchar(64) NOT NULL,
  line_index           int NOT NULL,
  sales_order_item_id  varchar(64) NULL REFERENCES sales_order_items (id),   -- written by the server only
  description text, sku varchar(64), qty numeric(14,3), unit varchar(20), rate numeric(14,2),
  discount_pct numeric(5,2), tax_pct numeric(5,2), hsn varchar(10), sac varchar(10),
  received_qty numeric(14,3) DEFAULT 0, actual_unit_cost numeric(14,2),
  PRIMARY KEY (purchase_order_id, line_index)
);

-- The "raise vendor POs" outbox: one open event per order.
CREATE TABLE fulfilment_outbox (
  id varchar(64) PRIMARY KEY, tenant_id varchar(64) NOT NULL,
  kind varchar(24) NOT NULL DEFAULT 'generate_pos', sale_id varchar(64) NOT NULL REFERENCES sales (id),
  open_key varchar(64) NULL,                              -- = sale_id while pending / processing / failed
  status varchar(12) NOT NULL CHECK (status IN ('pending', 'processing', 'failed', 'done', 'dead')),
  reason varchar(40), attempts int DEFAULT 0, lease_until timestamptz, error text, result jsonb,
  created_at timestamptz NOT NULL, updated_at timestamptz, done_at timestamptz
);
CREATE UNIQUE INDEX uniq_tenant_open_key ON fulfilment_outbox (tenant_id, open_key) WHERE open_key > '';

-- Goods receipt notes: goods_receipts (existing, one per issued PO) gains a log of each receipt.
--   goods_receipts.receipts[] = {id, at, by, vendor_invoice_no, lines: [{index, qty, actual_unit_cost}]}
-- The vendor's bill for what a receipt brought in (one per PO and vendor invoice number).
CREATE TABLE vendor_bills (
  id varchar(64) PRIMARY KEY, tenant_id varchar(64) NOT NULL,
  purchase_order_id varchar(64) NOT NULL REFERENCES purchase_orders (id), po_no varchar(40),
  vendor_id varchar(64) REFERENCES vendors (id), vendor_invoice_no varchar(60) NOT NULL, date date,
  sale_id varchar(64), project_id varchar(64), division varchar(40),
  lines jsonb NOT NULL, subtotal numeric(14,2), tax_total numeric(14,2), total numeric(14,2),
  goods_value numeric(14,2), services_value numeric(14,2),          -- HSN / SAC kept apart for Tally
  tally_push jsonb, created_at timestamptz NOT NULL, updated_at timestamptz,
  UNIQUE (tenant_id, purchase_order_id, vendor_invoice_no)
);

-- Payments to the vendor against a PO (advance / part / balance).
CREATE TABLE vendor_payments (
  id varchar(64) PRIMARY KEY, tenant_id varchar(64) NOT NULL,
  purchase_order_id varchar(64) NOT NULL REFERENCES purchase_orders (id), po_no varchar(40),
  vendor_id varchar(64) REFERENCES vendors (id), sale_id varchar(64), project_id varchar(64), division varchar(40),
  date date NOT NULL, amount numeric(14,2) NOT NULL CHECK (amount > 0),
  mode varchar(10) CHECK (mode IN ('Bank', 'UPI', 'Cheque', 'Cash', 'Other')),
  kind varchar(10) CHECK (kind IN ('advance', 'part', 'balance')),
  reference_no varchar(80), remarks text, request_id varchar(80),
  wallet_id varchar(64), cashbook_entry_id varchar(64),          -- paid out of a CRM wallet: its Cashbook entry
  status varchar(10) NOT NULL CHECK (status IN ('Recorded', 'Cancelled')),
  tally_push jsonb, by_user varchar(80), created_at timestamptz NOT NULL
);
CREATE INDEX vendor_payments_po ON vendor_payments (tenant_id, purchase_order_id);

-- tally_outbox (existing) = the tally_sync_outbox: new kinds 'purchase_bill' (vendor_bills, REMOTEID
-- madio-crm:purchase_bill:<id>) and 'vendor_payment' (vendor_payments, madio-crm:vendor_payment:<id>).
-- cashbook_entries gains vendor_payment_id (the wallet side of a vendor payment; never counted twice on the PO).
-- tally_purchases gains crm_vendor_bill_id (Tally's copy of a bill the CRM sent).
