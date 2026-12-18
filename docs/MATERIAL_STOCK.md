# Material stock (MAP Materials)

Stock → **MAP Materials** (`/materials`, `frontend/src/pages/MapMaterials.jsx`). MAP buys its paints, textures and
tools from a manufacturing partner (Heuristic Formulations, Tally-printed tax invoices). This screen keeps that
material in stock, loads the partner's invoices, records what goes to each project's site, and charges the cost of
what was used to the project's P&L. The division switch also shows Furniture and D&W material the same way.

## 1. Load a vendor invoice (accounts team)
**Load vendor invoice** → pick the PDF (Excel or a photo also work). Nothing is stocked until you press Add.

What is read (`po_reader`, the same reader as the PO / vendor document tools):
- invoice number and date, the vendor (by GSTIN, else the printed name; Tally's capital-letter letterhead counts);
- each line: description, HSN, quantity, unit, rate, GST, and the **batch** printed under it ("Batch : 261029AETW01");
- the PO it quotes ("Reference No. & Date. AF/26-27/225"): when that PO is in the CRM the receipt is linked to it and a
  note says not to also use Receive goods on that PO (the goods would be counted twice);
- the total, with Tally's "Rounding Off"; IGST's rate is worked out from the tax charged when only the HSN summary
  prints it.

Tally sometimes writes stray NUL bytes into the PDF's page dictionary, which the PDF library refused ("This file is
not a PDF the CRM can open"). A PDF that reads empty is read again with those bytes blanked outside the content
streams (`po_reader._scrub_pdf`; same length, so the file's offsets still hold).

You check, per line: tick / untick, batch, quantity, unit (the invoice's "CONT" / "PCS" are matched to the company's
units list, `material_stock.unit_for`; "cont" was added to the default list), and **where it goes**: an existing
stock item (one with the same name in the division is picked for you) or a new one (code continues the series,
name editable). Then **Add to stock**:
- new items are made by the same builder as Receive goods (`_stock_item_from_po`), division MAP, vendor, HSN, GST;
- each line is a **Receipt** in the stock ledger with `receipt_id`, `batch` and `unit_cost`;
- a topped-up item's landing cost becomes the **average** of what was on the shelf and what came in
  (`material_stock.average_cost`); prices are before GST (the invoice's GST is input credit);
- one `material_receipts` row (MR-YYMM-NNN) keeps the invoice no / date, vendor, PO, lines and totals;
- the PDF is kept in Documents (`entity_type = material_receipt`), opened from the Invoices tab;
- **the same vendor invoice can't be loaded twice** (`material_stock.invoice_key`: vendor + invoice no).

**Undo** (Invoices tab, Stock edit grant) takes a wrongly loaded invoice back off the shelf with an Adjustment per
line. It is refused once some of that material has been used or sold; items it made stay.

### Against a purchase order

When the invoice quotes a PO in the CRM, the receipt is linked to it and the PO remembers it: **Receive goods** on
that PO is refused (the goods are in stock already). If the PO is Issued, **This invoice brings in the rest of the
PO** (ticked by default) marks it Received and closes its goods receipt, so it stops showing as stock on its way.
Undoing the receipt takes it off the PO and, if it completed the PO, puts the PO and its goods receipt back as they
were. A PO already partly received with Receive goods can't take an invoice here (finish it there, or save the
invoice without the PO).

## 2. Material used on a project
**Record material used** (on this screen, or the project page's **Material used** card): project, date, note, and
each item with how much went. Not more than is on hand. Each line is an **Issue** with `project_use: true`,
`project_id`, `usage_id`, `unit_cost` (the item's average landing cost at that moment) and `cost_value`.

Unused material back from the site: **Bring back** on that line (project page) → a **Return** with the same flag and
`returns_move_id`, at the cost it went out at. Not more than is still out.

## 3. Project P&L
The net cost (issued − brought back, `material_stock.used_cost`) is charged to the project in:
- **project costing** (`GET /projects/{id}/costing`, Projects → Ops): `stock_material`, added to the actual total
  as its own row "Stock material used" (the typed Material category is for anything else);
- **Deal P&L** (`finance_lineage.deal_lineage`): `material_cost`, taken off gross margin beside vendor cost, and a
  "Stock material used" step in the chain (only when there is some);
- **Project P&L report** (`csv_engine.compute_project_pnl`): added to `material_cost`, also as `stock_material_cost`.

The **Company P&L** counts purchases when they are made, not when material is used:
- an invoice loaded **without a CRM PO** is a purchase in its own right: its value before GST goes into "Vendor orders &
  POs" on the invoice date, in its division (`statement.material_purchases` shows how much of that line it is);
- an invoice linked to a PO is left to the PO (the PO is the cost), and an undone invoice is not counted;
- paying for it is not counted again: a Tally payment whose bill reference is the invoice number is recorded as a
  Vendor payment against it (`cashbook_entries.material_receipt_id`, `_material_receipt_for_bills`), which the P&L
  leaves out. A payment typed into a CRM wallet by hand should be ticked "not spending" (`pnl_exclude`).

Don't charge the same material twice: material bought on a PO **linked to the project** is already that project's
vendor cost; record use from stock only for material bought into general stock.

## Who can do what
- See the screen, stock and invoices: Stock (`inventory`) view. Amounts (cost, value, invoice totals) only for
  landing-price holders (`view_cost`: admin, accountant, "Can see landing price").
- Load an invoice: Stock create (an accounts Role needs Stock create ticked).
- Undo an invoice: Stock edit.
- Record use / bring back: Stock create **or** Projects edit, on a project in the person's scope.
- The project card's cost: people who see project money (`_may_see_project_financials`).

## Where
`backend/material_stock.py` (pure rules), "Material stock" block of `server.py`:
`POST /material-receipts/read`, `POST /material-receipts`, `GET /material-receipts[/{id}]`,
`POST /material-receipts/{id}/undo`, `GET /material-stock?division=`, `GET /material-usage?division=`,
`GET|POST /projects/{id}/material-usage`, `POST /projects/{id}/material-usage/{move_id}/return`.
Screens: `pages/MapMaterials.jsx`, `components/materials/*` (invoice dialog, use dialog, project card).
Tests: `backend/tests/test_material_stock.py`, `MaterialInvoiceDialog.test.jsx`.
