# E-way bills and company GST details

Code: `backend/eway_bill.py` (rules, NIC JSON), the E-WAY BILLS block in `backend/server.py`, `frontend/src/components/EWayBillDialog.jsx`,
`frontend/src/components/CompanyGstManager.jsx` (Master Data → Company & GST), `frontend/src/lib/gstPlaces.js`. Tests: `backend/tests/test_eway_bill.py`.

## Compared with Salesforce and Dynamics 365

Salesforce has no GST or e-way bill feature of its own (partners add it). Dynamics 365 (Business Central and Finance, India
localisation) keeps GST registration per location, checks the e-way bill fields on the posted invoice and exports a file for the NIC
portal, then records the number the portal gives. The CRM follows that model: company and dispatch-place GST details in Master
Data, Part A taken from the issued tax invoice, a file for the portal's bulk upload, and the number typed back. Direct generation
through a GST Suvidha Provider (GSP) API can come later; it needs a GSP account and API credentials.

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

## Not built yet

E-invoice (IRN) for companies over ₹5 crore turnover; GSP API generation; Part B updates and extensions through an API;
consolidated e-way bills.

## Where this differs from the spec we were given

The spec asked for `POST /api/eway-bills`, `GET /api/eway-bills/{invoice_id}/json` and storage in `backend/data/`. The CRM keeps
everything in MongoDB per company and hangs the e-way bill off the invoice (`/invoices/{id}/eway-bill`); the download is a `POST`
because it changes the status. The spec flagged every interstate invoice; the law and this module go by value.
