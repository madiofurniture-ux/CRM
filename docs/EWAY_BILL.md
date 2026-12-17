# E-way bills and company GST details

Code: `backend/eway_bill.py` (rules, NIC JSON), `backend/eway_provider.py` (how a bill is made: the offline file today, a GSP
later), the E-WAY BILLS block in `backend/server.py`, `frontend/src/components/EWayBillDialog.jsx` (invoices and delivery challans),
`frontend/src/components/CompanyGstManager.jsx` (Master Data → Company & GST), `frontend/src/lib/gstPlaces.js`. Tests: `backend/tests/test_eway_bill.py`.

## Compared with Salesforce and Dynamics 365

Salesforce has no GST or e-way bill feature of its own (partners add it). Dynamics 365 (Business Central and Finance, India
localisation) keeps GST registration per location, checks the e-way bill fields on the posted invoice and exports a file for the NIC
portal, then records the number the portal gives. The CRM follows that model: company and dispatch-place GST details in Master
Data, Part A taken from the issued tax invoice, a file for the portal's bulk upload, and the number typed back. Direct generation
through a GST Suvidha Provider (GSP) API can come later; it needs a GSP account and API credentials.

Dec 2026 addition, same comparison: Dynamics 365 India also makes e-way bills on delivery challans and transfer shipments (goods that
move before or without a tax invoice, sub-type "Others" / "For Own Use" / "Job Work"), lets the vehicle be updated after generation,
and shows the validity on the document. Salesforce still relies on AppExchange partners (GSP-backed apps) for all of it. The CRM now
does the same on delivery challans, checks which sub-type goes with which document, prints the number on the invoice and challan,
and flags bills that are about to expire.

## Company & GST (Master Data)

`/settings/office` (one per company) now also holds `legal_name`, `pincode`, `phone`, `email`, bank details (`bank_name`,
`bank_account_name`, `bank_account_no`, `bank_ifsc`, `bank_branch`), `upi_id`, `signatory`, `dispatch_places` and `eway_threshold`
(₹50,000 unless changed). `PUT /settings/office` saves only the fields sent (the attendance geofence stays) and checks: the GSTIN's
format and check character, that its first two digits match the GST state, 6-digit PIN codes, IFSC and UPI formats. Each dispatch
place (Main Store, Bollaram Godown, …: at most 10) has a name, address, city, PIN, state and an optional GSTIN for a place
registered separately; without one it uses the company GSTIN. The tax invoice print uses the legal name, PIN, phone, email, an HSN /
SAC tax summary, the bank and UPI details (with a space for the UPI QR) and the signatory.

## When an e-way bill is needed

By law, when goods worth more than ₹50,000 move, within the state or across states. The CRM counts the invoice total less service
lines (SAC 99…, e.g. freight 9965) and flags issued invoices above the company's limit as "E-way bill needed". Interstate supply is
shown but doesn't by itself make one needed. Cancelled invoices and invoices from Tally never need one here.

## Flow (`/invoices/{id}/eway-bill`, rides the `invoice-gen` grant)

| Step | Route | Status |
|---|---|---|
| Open | `GET` (invoice, requirement, saved bill or a draft, dispatch places, problems, the JSON as it stands) | Draft |
| Fill Part A choices and Part B | `PUT` (dispatch place, ship-to, sub-type, mode, distance, vehicle, transporter, LR) | |
| Download the NIC file | `POST …/export` (422 with `errors` while anything is missing) | JSON Exported |
| Type the number the portal gave | `POST …/generated` `{ewb_no, ewb_date}`; validity = 1 day per 200 km (ODC 20 km), to 23:59 of the last day | Generated |
| Cancelled on the portal | `POST …/cancel` `{reason}` | Cancelled |

After generation only Part B can change (a vehicle change is logged), as on the portal. `GET /eway-bills` lists status and number per
invoice for the list. Saved in the `eway_bills` collection (one per invoice, tenant-scoped), with a short log.

Checks before the file: supplier and recipient GSTIN (or URP), state codes, PINs, HSN on every goods line (4 to 8 digits), invoice
issued with a number of up to 16 characters, distance 1 to 4,000 km, a vehicle number (e.g. TS09AB1234 or a BH number) or
transporter ID for road, an LR/RR/AWB number and date for rail, air or ship.

The file follows the portal's bulk-upload format (`version`, `billLists`). Service lines go into "other value", not the item list.
Bill-to-ship-to (transaction type 2) is used when a different ship-to name is given. Test the first file on the portal (Generate →
Bulk upload) before relying on it.

## Delivery challans (`/delivery-challans/{id}/eway-bill`, rides the `sales` grant like the challan)

Same five routes and statuses as invoices. The challan carries quantities only, so the bill values each challan line at its order's
own selling rate: the order line (or its quotation's lines of the current version) goes through `lifecycle.invoice_lines_from_sale`,
exactly as the tax invoice would value it (quotation discount spread as a %, the quotation's GST rate), and the per-unit value is the
whole order line over its ordered quantity (`eway_bill.challan_document`). Landing prices, cost rates and margins never enter it:
the screen gets only `eway_bill.SAFE_LINE_FIELDS` for invoices and challans alike. GSTIN and place of supply come from the order,
else its quotation, else the customer. A line with no price on the order (a typed line) is listed as a problem, and the file is
refused; use the invoice's e-way bill then. A challan bill always has document type Delivery Challan and starts as Outward ·
"Others: Delivery to buyer", with ship-to filled from the challan's delivery address (line 1, line 2, town, PIN) and the challan's
vehicle and transporter. Only Draft and Dispatched challans (goods still to move) can get a file. When the order already has a sent
or paid tax invoice, the screen says to make the bill on the invoice when the goods go under it. The challan PDF prints
"E-Way Bill: number (valid till …)" once generated.

## Checks added Dec 2026

- Sub-type and document must match as the portal pairs them (`eway_bill.ALLOWED_DOCS`): a tax invoice is Supply or Others; a
  challan is Job Work, For Own Use, Exhibition or Fairs, Line Sales, Recipient Not Known, Sales Return (inward) or Others.
- "Others" needs a description of up to 20 characters (`subSupplyDesc` in the file).
- When both PIN codes are the same, the distance can be at most 100 km.
- The screen offers the distance used last time between the same two PIN codes (`from_pin` / `to_pin` saved on each bill).

## Expiry flag

`GET /eway-bills?kind=invoice|challan|all` (invoice is the default, as before) returns each generated bill's `expiry`: Valid,
Expiring soon (8 hours or less left), Expired, or Delivered (challan delivered, or the invoice's order marked Delivered), with
`can_extend` inside the portal's window (8 hours either side of expiry). The invoice list, the challan list and the e-way bill screen
show it; extending is done on the portal (Part B → Extend validity) and the new validity recorded here (see below).

## Register, cancel window, extensions and a new bill after cancelling (Dec 17 2026)

- **Register** (`/eway-bills`, Money → Tax Invoices strip): every bill on invoices and challans this person may see, opening on
  *Needs action* (file downloaded but no number typed back; generated bills expiring or expired with goods still on the way).
  Each row opens the same dialog. `GET /eway-bills?kind=all` now also returns customer, document date, division, vehicle,
  distance, and how many times a bill was extended or re-made.
- **Cancel window**: the portal cancels a generated bill only within 24 hours, so `POST …/eway-bill/cancel` refuses a generated
  bill older than that (409, with what to do instead). A downloaded file that was never generated can be dropped any time.
  The dialog asks for the reason inline (no browser pop-up).
- **Extension**: `POST …/eway-bill/extend` records an extension done on the portal: new valid-until, the portal's reason
  (Natural Calamity, Law and Order Situation, Transshipment, Accident, Others; Others needs remarks), distance left and a new
  vehicle if it changed. Earlier validities stay in `extensions` and the log.
- **New bill after cancelling**: `POST …/eway-bill/renew` turns a cancelled bill back into a Draft for the same document, keeping
  Part A and Part B, and moves the cancelled number to `previous_bills`. The portal gives the new bill a new number.

Salesforce and Dynamics have no e-way bill of their own; Indian partners add it as an app (ClearTax or Masters India on
AppExchange, or Dynamics 365 Finance's India localisation, which keeps one e-way bill record per document with history and a
status register). We borrowed that shape: one record per document with its history, and one register filtered by what needs
doing.

## GSP option (not set up; needs the owner's OK on cost)

`eway_provider.py` has the seam: `office.eway_provider` = "offline" (default, the free bulk file) or "gsp", whose `Gsp` class
refuses until an account exists. A GSP (for example Masters India, ClearTax, GSTZen) would generate, update Part B, extend and cancel
straight from the CRM with an API user made on the e-way bill portal. GSPs charge per bill or by yearly plan; one published price
(GSTZen, read Dec 16 2026) is 35 paise a bill with storage, on a minimum of 25,000 bills a year per GSTIN (about ₹8,750 a year plus
GST), and 18 paise without storage on a 50,000 minimum. Small plans are usually quoted on request.

## Not built yet

E-invoice (IRN) for companies over ₹5 crore turnover; GSP API generation (seam only); Part B updates and extensions through an API (they are recorded by hand today);
consolidated e-way bills; transfers between our own places (Bollaram godown to Kondapur showroom) with no order behind them.

## Where this differs from the spec we were given

The spec asked for `POST /api/eway-bills`, `GET /api/eway-bills/{invoice_id}/json` and storage in `backend/data/`. The CRM keeps
everything in MongoDB per company and hangs the e-way bill off the invoice (`/invoices/{id}/eway-bill`); the download is a `POST`
because it changes the status. The spec flagged every interstate invoice; the law and this module go by value.
