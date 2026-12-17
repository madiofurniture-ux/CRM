# MAP order sheets

The Madio Architectural Plasters team orders material from a vendor on an Excel sheet:

| S no | Finish | Colour | Material Quantity | PO no |
|---|---|---|---|---|
| 1 | Pearl polo 24020509 | Same as Pannel | 1) Pearl polo 4kg 2) ABC 2kg | AF/26-27/236 |
| 3 | Silcol 26112305 | 8301 Coal Mine | 80sft | AF/26-27/235 |

with an orange heading row, the PO number in red and a note at the foot ("Note: Please Send Stainer Seperately").
An order sheet is that sheet inside the CRM. Purchase Orders → **Order sheets** (`/purchase-orders/sheets`).

## How it works

- **One sheet = one vendor.** Pick the vendor, the date and the division (MAP by default), then type the rows.
- **Each row is a purchase order line.** Saving groups the rows by the PO no column:
  - a blank PO no puts the row on one new **Draft** PO for the sheet's vendor (numbered as any new PO, e.g. `AF/26-27/237`), and the
    number is written back into the row;
  - a PO number that is in the CRM puts the row on that PO, next to the lines it already has, if it is the same vendor's, still
    Draft or Issued, and nothing on it has been received;
  - an administrator may type a number that is not in the CRM yet (a paper PO): a new PO is made with it. Anyone else is asked to leave
    it blank.
- Saving again **replaces the sheet's own lines** on those POs; other lines stay. A rate, discount or GST already typed on the PO
  for a row is kept, so the purchasing desk can price the PO while the team keeps editing the sheet.
- A row taken off the sheet comes off its PO. A Draft PO the sheet raised that is left with no lines is set to **Cancelled**.
- Everything is checked before anything is written: another vendor's PO, a PO already received or cancelled, a line tied to a sales
  order that would move, or two people saving the same sheet at once (the second is asked to open it again) is refused with nothing
  changed.
- **Mark as sent** records who sent it and when. **Excel** downloads the sheet as `.xlsx` in the same layout; **Print** opens a
  printable A4 copy.
- Deleting a sheet takes its rows off the POs first (refused while one of those POs has been received).

The POs then go on as any PO: sign-off, Issued, goods receipt, vendor bill, payments, P&L.

## The grid

| Key | Does |
|---|---|
| Arrow keys, Tab, Shift+Tab | move between cells (Tab at the end of the last row adds a row) |
| Type, Enter or F2 | edit the cell (typing replaces what is there) |
| Alt+Enter | a new line inside the cell (Material Quantity is one material a line) |
| Enter | keep the edit and go down |
| Esc | drop the edit |
| Delete / Backspace | clear the cell |
| Ctrl+D | duplicate the row |
| Ctrl+V | paste cells copied from Excel or Google Sheets, several rows at once; a copied S no column is dropped |

Buttons: Insert row, Duplicate, Delete row, Add row. The PO no cell offers the vendor's open PO numbers.

## Quantities

Each Material Quantity line is read as name + quantity + unit: `1) Pearl polo 4kg` → Pearl polo, 4 kg; `80sft` → 80 sft;
`80 sq.ft` → 80 sq.ft. A line ending in a bare number without a unit (`ABC22DS 24012713`) is a code, not a quantity. The PO line gets the
total when every line has the same unit (Pearl 4 kg + ABC 2 kg = 6 kg), otherwise 1 lot; the full list is kept on the line
(`materials`) and shown in the sheet.

## Data

- `order_sheets` (tenant collection): `sheet_no` (OS-YYMM-NNN), `vendor_id/name/code`, `date`, `division`, `note`, `status`
  (Draft / Sent), `sent_at/by`, `rows[]` (`id`, `finish`, `colour`, `materials[]` {name, qty, unit}, `po_no`, `po_id`), `by_user`.
- PO lines (`PurchaseLineItem`): `finish`, `colour`, `materials`, `sheet_id`, `sheet_row_id`. PO: `order_sheet_id` (the sheet that
  raised it; written only by the sheet's save).
- Routes: `GET/POST /order-sheets`, `GET/PUT/DELETE /order-sheets/{id}`, `GET /order-sheets/{id}/xlsx`. Stock ("inventory") grant;
  the owner scope works as on POs. Code: `backend/order_sheet.py`, `server.py` "Order sheets", `frontend/src/pages/OrderSheets.jsx`,
  `frontend/src/lib/orderSheetGrid.js`.

## Salesforce and Dynamics 365

- **Dynamics 365 Supply Chain** is the closest match: purchase requisition lines are typed in an editable grid, can be opened and
  saved back with *Open in Excel*, and *release* turns approved lines into purchase orders consolidated by vendor; a line cannot be
  changed once it has been received. The order sheet takes the grid, the Excel round trip (paste in, download), the consolidation into
  POs by PO number, and the lock once goods are received.
- **Salesforce** has no purchasing module of its own (procurement comes from AppExchange or ERP links). Its spreadsheet-like editing is
  the CPQ *Quote Line Editor* and Lightning inline edit in list views: keyboard editing in place, add / clone / delete lines. Those
  keyboard habits are what the grid follows.
- Left out for now: a separate approval step for the sheet itself (the PO's own sign-off still applies).

## Excel in and out (2026-12-13)

- **Upload Excel** on the sheet reads an `.xlsx`, `.xls` or `.csv` into the grid, under any rows already there, to check and
  save (`POST /order-sheets/read`; nothing is saved by the read). Two layouts are understood from their heading row: the team's own
  (Finish | Colour | Material Quantity | PO no, the same file **Excel** downloads, so a sheet can go out and come back), or a plain
  item list (Item / Description | Qty | Unit, with an optional PO column), where each row becomes one material. A "Note:" row at
  the foot becomes the sheet's note when it has none of its own. Numbered material lines run together by a spreadsheet
  ("1) Pearl polo 4kg 2) ABC 2kg") are split back. A Remarks column is read but not shown on the screen yet.
- **Purchase orders** have an Excel download beside the PDF (`GET /purchase-orders/{id}/xlsx`, `po_excel.py`): the same lines and
  totals, numbers as numbers and the amount as a formula, so the vendor or accounts can work in it. The cash part of a half-billed
  PO is left out for people who don't see landing prices, as on the screen.
- Dynamics 365's *Open in Excel* edits records live through an add-in; here the file is read into the grid and saved from there,
  which keeps every check a save makes (PO locks, vendor, numbering).
