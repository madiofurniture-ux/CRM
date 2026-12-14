# Stock codes (SKUs) are given automatically

Decided 2026-12-14 (Jags: "SKU is not automatically generated and to be manually added and that needs fixing").

## What happens
- **Add Item** (Inventory): leave **SKU** blank and pick the item's **Division**. The form shows the code it will get
  ("Auto: MF-0644"); the code is given when the item is saved, so it can move on by one if someone else saves first.
  The saved message says which code it got.
- **Receive goods** on a purchase order and **Load a vendor document / MAP Materials**: the suggested code for a new
  item is in the PO's (or document's) division series, not the company's busiest series. It can still be changed.
- A code typed by hand is kept as typed (checked unique as before). **Existing codes never change**, and editing an
  item never gives it a new code.

## The series
- Prefix: the division's **SKU prefix** in Business Settings → Divisions (MADIO: Furniture `MF`, MAP `MAP`,
  D&W `DW`). An item with no division, or a division with no prefix, carries on the company's most used series.
- Then a running number. The separator and width follow how the company already writes that prefix (`MF-0643` keeps
  `-` and 4 digits; `MAP0007` keeps no separator); a new prefix starts at `-0001`.
- The number carries on from the highest code in use in that series, across stock and the Virtual Catalogue
  (`lc.sku_series`, `lc.next_sku`).
- Handed out once (`_next_item_sku`): a per-company counter per series (`record_counters`, key
  `inventory.sku:<series>`, the same mechanism as quotation and invoice numbers, `_claim_series_no`) is raised to
  the highest code in use, then moved on with one atomic `$inc`. Two items saved at the same moment get two codes; a
  code typed ahead of the series ("MF-0700") is never handed out later. A save refused after the code was given
  (a bad field) leaves a gap, as Salesforce Auto Number does.
- A code typed by hand and the same code handed out automatically at the same moment can't both be saved: from its
  duplicate check until the item is written, a code is held for that save (`_hold_sku`, released in
  `_inventory_after_write`, let go after 30 s if the save fails; one server process). A blank save skips a held code;
  a typed one that is held is refused ("being given to another item"). The database itself does not yet refuse a
  second item with the same code: a unique (tenant, sku) index waits on a check of the live data for duplicates
  (docs/INVENTORY_REVAMP_PLAN.md, step 4).
- A division's SKU prefix must be 1 to 10 letters or numbers, starting with a letter. Business Settings refuses
  another (`lc.sku_prefix_problems`); one saved before that check stops the automatic code with a message naming the
  setting (a typed code still saves) rather than quietly using another series.
- `GET /inventory/next-sku?division=` (inventory create grant) previews the next code without claiming it.

## How Salesforce and Dynamics do it (and what we took)
| | Salesforce | Dynamics 365 | MADIO CRM |
|---|---|---|---|
| Product code | Product2.ProductCode is free text; an Auto Number field (`MF-{0000}`) numbers records once, never reused | Sales: Product ID typed. Supply Chain: item number from a **number sequence** (constant segment + running number, per legal entity), manual override allowed | Division prefix + running number, counter handed out once, typed codes allowed |
| Per product line | One Auto Number format per field; a prefix per line needs a flow or formula | One sequence per company for product numbers; a prefix per line needs extra setup | One series per division prefix |
| Category in the code | Not encoded | Not encoded (category hierarchy is separate) | Not encoded: recategorising an item would make its code wrong |
| Gaps | Possible (failed saves) | Continuous sequences possible but slower | Possible (refused saves) |

Best of both: Dynamics' per-line number sequence with a manual override, and Salesforce's atomic hand-out.

## Tests
`backend/tests/test_stock_sku.py` (series rules, API create / edit / preview / prefix change / unusable prefix / items saved together / typed and automatic code at once),
`frontend/src/pages/Inventory.test.jsx` (the form's Auto code and Division field).
