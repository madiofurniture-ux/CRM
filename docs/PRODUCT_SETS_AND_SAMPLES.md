# Product sets and the Sample Library

Two objects added to Stock (December 2026), following how furniture retailers run their stock and how
Salesforce models bundles and record types.

## What the trade does

- **Track pieces, sell sets.** Furniture ERPs (STORIS, Cin7, Lightspeed) keep every piece that can stand on the
  floor or be sold alone as its own stock item (the 3-seater, the 2-seater, the 1-seater) and describe a set as a
  *kit / package* of those pieces. Stock is counted once, per piece; "how many sets can I sell" is worked out from
  the pieces. Salesforce Revenue Cloud does the same with a bundle product and its bundle components.
- **A customer who wants a different mix** (3+2 instead of 3+1+1, or only the 3-seater) buys another set over the
  same pieces, or the piece alone. Nothing has to be "broken" out of a set.
- **Swatches are a lending library.** Fabric and leather swatches, swatch books and finish boards are physical
  samples that go home with customers and designers. Showrooms keep each sample with its collection, colour code,
  composition and grade, count the copies, and check them out with a due-back date, as a library does.
- **Finish samples made for a client need sign-off.** A texture-paint board is often made for one customer's
  colour and finish; it is tracked with its size, finish, colour and substrate, and approved or rejected.

## Sets (`product_sets`, `backend/product_sets.py`)

- A set: code (`SET-0001` … or typed), name, category, division, configuration (`3+1+1`, read from the pieces'
  "N seater" names), set price before GST (blank = the pieces' MRPs added up), and `components`
  `[{sku, qty, label}]`: stock items only (not sets, not Virtual Catalogue items).
- Sets free to sell = the fewest whole sets the free pieces make (`product_sets.available`); the record page names
  the piece that runs out first.
- The product picker (`GET /inventory/lookup`) offers sets beside their pieces (`set: true`, `unit: "set"`, its
  pieces); Store Walk marks them "Set 3+1+1"; `POST /quotes/stock-check` counts them in whole sets.
  `_products_by_sku` prices and pictures a set line from the set (else its pieces).
- Stock moves by piece: a sales order for a set holds its pieces (`_reserve_for_sale`, `ref_set_sku`), the
  invoice issues them and a credit note returns them (`_expand_sets` in `_sync_invoice_stock`,
  `_invoice_stock_warnings` and the credit-note restock). The set itself is never stock.
- Once an order carries a set, its pieces can't change and it can't be deleted (make a new set, switch the old one
  to Inactive), so an invoice always issues what the order held.
- Screens: Stock → Product Sets (`/product-sets`), record page `/product-sets/:id` (Pieces with their stock,
  Details, History; Orders related list). Rides the Stock (`inventory`) grant.

## Sets billed one piece per line

A vendor often bills a 3+2 sofa as two lines (the 3-seater, the 2-seater), so loading the PO, the invoice or the
vendor's document makes two stock items. That is right: each piece is counted once and can be sold alone. The set is
made over them:

- **Receive goods**: when two or more lines become new items, tick "These new items are pieces of one set" (and name
  it). After receiving, the set is made over the new items, each piece's share worked out from what arrived
  (1 three-seater + 2 one-seaters = 1 and 2; `lib/setDraft.js`).
- **Add from vendor document**: the done screen offers "These are pieces of one set: make the set" (the set form,
  filled in).
- **Inventory list**: tick the pieces (2 to 12) → **Make a set**. The set form opens with the pieces and a name from
  what their names share ("Aria 3 seater" + "Aria 2 seater" → "Aria set").
- A piece that belongs to a set says "In set SET-0003" on its card.
- Salesforce CPQ (product bundles with options) and Dynamics 365 (product bundles / kits) do the same: the
  components stay their own products, the bundle is sold as one line.

## Samples (`samples`, `sample_checkouts`, `backend/samples.py`)

- One object, record types: **fabric** (collection, colour, code, composition, grade, rub count), **leather**
  (collection, colour, code, leather type / finish, hide, thickness), **finish** = MAP finish sample (finish /
  texture, colour, shade code, size + width / height mm, substrate, customer approval), **other**. Each has a
  colour swatch (`colour_hex`) and a picture, `copies` (physical pieces), where it is kept, status Available /
  Discontinued / Lost ("Checked out" is shown when every copy is out). Numbered `SMP-0001` ….
- A MAP sample made for someone links a lead / customer / project (`lead_id`, `customer_id`, `project_id`,
  `made_for_name`) and carries `approval` Pending / Approved / Rejected (stamped `approval_by` / `approval_at`).
- Check-outs: lend N copies to a lead, customer, architect, project, staff member or anyone typed, until a due date
  (default 7 days). It ends Returned, Kept (the customer keeps it) or Lost; Kept and Lost take the copies off the
  sample. Lends and returns take turns per company, so two people can't lend the last copy twice.
- Screens: Sample Library (`/samples`, in the Stock app and on the Catalogues strip): tiles (samples, copies out,
  due today, overdue), list views All / Available / Lent out / Overdue, type filter, search, Lend on each row.
  Record page `/samples/:id` (Details by type, Lending, History; approval bar for a MAP sample). A **Samples**
  related list on lead, architect and project pages shows what they have (with Returned) and what was made for
  them, lends a sample to them, and (lead / customer / project) makes a MAP sample for them.
- Access: seeing the library and lending / taking back needs the Stock **or** Quotations view grant (the showroom
  team hands swatches out); adding, editing and deleting samples needs Stock create / edit / delete.
- Routes: `GET /samples`, `GET /samples/summary`, `GET /samples/{id}/context`, `POST|PUT|DELETE /samples[/{id}]`,
  `POST|DELETE /samples/{id}/picture`, `POST /samples/{id}/checkouts`, `POST /sample-checkouts/{id}/return`,
  `GET /sample-checkouts?ref_type=&ref_id=`.

## Stock tied to sales and purchases

- Sales: an issued invoice (Sent / Paid) takes its pieces out of stock (`_sync_invoice_stock`); an order holds them
  first. When the last piece goes out the item reads **Sold** (`_bump_item_qty`, status kept in
  `status_before_sold`); stock coming back (a cancelled invoice, a credit note, a receipt) puts it back on sale.
- Purchases: stock goes up when goods are received against the PO (Receive goods), whether or not the vendor is
  paid yet (jags, 2026-12-04). The item's record page lists **Bought on** (the POs it was received on) with the
  vendor's Paid / Part paid / Unpaid and balance, for landing-price holders with the Cashbook grant
  (`_item_purchases`), and **Sold on invoices** (`_item_invoices`; invoice number and customer with the invoice grant).

## Not built yet

- Which covers (swatches) a sofa can be ordered in, and picking the cover on a quotation line.
- Customer page related list (the customer record page has its own layout; leads carry it today).
- Loading swatch books from a supplier's sheet.
