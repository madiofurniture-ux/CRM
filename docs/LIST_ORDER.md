# How lists are ordered

**Every list comes in the record's own date (newest first), then its document number**: quotation AF-2611-012 above
AF-2611-011, today's walk-ins above last month's. Then when it was made, then its id, so records of one day, or a batch
loaded in one go (the go-live import stamps every record of a day alike), come in a steady order instead of however the
database held them. A record with no date sorts last. `lifecycle.LIST_ORDER` / `list_order(collection)` is the one table,
used by the generic lists (`make_crud`) and the custom list routes (payments, projects, stock movements, challans,
cashbook, service tickets, site surveys, finance payments, leads).

| List | Order |
|---|---|
| Visitors, Calls, Petty cash, Cashbook entries | date |
| Leads | date, lead id |
| Quotations | date, quote number |
| Sales orders | date, sale number |
| Invoices | date, invoice number |
| Purchase orders / Vendor orders | date, PO number / order code |
| Delivery challans | date, challan number |
| Payments | date, payment id |
| Stock movements | date, movement number |
| Projects | project number (newest first) |
| Customers | customer code (newest first) |
| Vendors, Stock items | code / SKU, A to Z |
| Architects, Teams, Roles, Sites, Floors | name, A to Z |

Anything not in the table is newest made first.

## Sorting a column yourself

The list headings on Quotations, Sales, Leads (list view), Visitors, Customers, Purchase Orders, Vendor Orders and the Stock
Ledger sort when clicked (`components/SortTh.jsx`, `hooks/useTableSort.js`). Dates, document numbers and amounts start newest /
biggest first; text starts A to Z; a second click reverses; a third goes back to the order sent. Numbers in text count as numbers
(`AF-2611-9` before `AF-2611-10`), capitals are ignored, and empty values always go last. The choice is remembered per page in
the browser. It sorts the rows already on screen (after the column filters).

Tests: `backend/tests/test_list_order.py`, `frontend/src/hooks/useTableSort.test.js`.
