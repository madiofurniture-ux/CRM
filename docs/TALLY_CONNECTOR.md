# Tally → CRM: the MADIO Tally Connector

The CRM stays in step with Tally live, the way Livekeeping does: within a
minute or two of a voucher or ledger being saved in Tally. Tally runs on the
office computer, which the cloud CRM can't reach, so a small program on that
computer does the work. It **reads** Tally's XML server locally and posts the
data to the CRM over HTTPS. No port in the office network is opened to the
internet: the connector only makes outgoing calls.

The other direction, **CRM → Tally**, now goes through the same connector:
see "CRM → Tally: invoices and receipts" below.

## The live link

The connector runs in the background (`--live`), started with Windows. Every
`live_seconds` (60) it:

1. sends the CRM a **heartbeat**: it is running, and whether it could read Tally
   (`POST /api/tally/heartbeat`). Finance → Tally shows **Connector online /
   offline** (no heartbeat for three intervals, at least 3 minutes) and **Tally
   open / not reachable** with Tally's reason (closed, company not open,
   XML server off), plus the last refresh and whether it failed;
2. sends anything queued for Tally (when `push_to_tally = yes`);
3. asks Tally for the company's **alteration counters** (`AltMstId`,
   `AltVchId`). They move whenever a master or voucher is saved. When they
   move it re-sends the last `live_days` (3) of vouchers plus ledgers and stock.
   If a Tally release does not report them, it looks every 5 minutes instead.
4. Every `full_minutes` (30), or when someone presses **Refresh now** in the
   CRM, it re-sends `days_back` (45) days. That also catches an edit to an older
   voucher.

Re-sending is always safe (everything is matched to what already arrived), so
"too often" only costs a little bandwidth. One copy runs at a time (a lock on
localhost port `lock_port`, 47931). The log rotates at 1 MB
(`tally_connector.log`, 3 old copies kept). The heartbeat also keeps the CRM's
Render service awake during office hours.

## What comes across

| From Tally | Into the CRM |
|---|---|
| Stock items: name, part no, HSN, GST rate, rate, closing stock | Inventory. Matched by part number (= CRM SKU) or name. **The CRM's own stock stays the stock of record**: Tally's closing stock is kept beside it ("Tally stock"). Inventory → *Tally vs CRM stock* lists differences, and *Accept Tally figure* books an audited adjustment. Items only in Tally are added with CRM stock 0. |
| Sundry Debtors ledgers | Customers. Matched by GSTIN, then name. Tally fills empty GSTIN/address/phone/email but never overwrites what the team keeps in the CRM. Tally's outstanding balance shows on the customer. |
| Sales vouchers (last 45 days, re-sent each run) | Read-only invoices marked *from Tally*, keyed by Tally's GUID, so re-sending updates in place. A voucher number already used by an invoice raised in the CRM is reported, not merged. Tally sales don't move CRM stock. |
| Receipt vouchers | Payments, one per bill reference (plus anything on account). They settle the matching Tally invoice. A receipt against an invoice raised **in the CRM** is kept unlinked and flagged, so the money isn't counted twice. Record those receipts in one place only. Cancelled receipts are removed. |
| Sundry Creditors ledgers | **Supplier balances** (`tally_ledgers`, Finance → Tally). Matched to Vendors by GSTIN, then name. A matched vendor gets `tally_payable` (what we owe) and empty GSTIN/phone filled in. Unmatched creditors (rent, power…) are only listed, never added to Vendors. Admin and accountant only, like supplier names. |
| Purchase vouchers | **Purchase bills**: a read-only copy (`tally_purchases`, keyed by GUID). Shows the supplier, their bill number (Tally's *Reference*), lines, GST and the matched vendor code. Not stock (receiving a PO moves CRM stock) and **not in the P&L**, which takes purchases from purchase orders: use it to check bills against POs. Admin and accountant only. |

Customer ledgers also land in `tally_ledgers` as **Customer balances**.

Every batch is logged: Finance → Tally → *Import log* shows what came in,
what was skipped and why. The page warns when nothing has arrived for two
hours.

## Setting it up: one click

1. **Enable Tally's XML server.** TallyPrime: Help (F1) → Settings →
   Connectivity → *Client/Server configuration* → TallyPrime acts as **Both**
   (or Server), Port **9000**. Keep the company open.
2. In the CRM: Finance → **Tally Sync** (`/finance/tally`) → **Set up on the Tally computer**. Type the
   company name as Tally shows it (or leave it blank for the company that is
   open) and press **Download setup**. That makes a new connector key (the old
   one stops working) and downloads `MADIO-Tally-Setup.bat`, with the CRM
   address and key filled in.
3. On the Tally computer, double-click the file. It:
   - finds Python 3.9+, or installs Python 3.12 for that Windows user with winget;
   - downloads the connector from the CRM website (`/downloads/tally-connector/`);
   - writes `tally_connector.ini` in `%LOCALAPPDATA%\MADIO\TallyConnector`;
   - runs `--check`;
   - starts the connector hidden and adds it to the user's Startup folder.

   No administrator rights are needed. Delete the downloaded file afterwards: it
   holds the key.
4. Within a minute or two the CRM shows **Connector online · Tally open**.

Run the setup again to update the connector. `uninstall_windows.bat` (in the
same folder on the website and in `tools/tally_connector`) stops it and takes
it out of Startup. If the older *Task Scheduler `--once`* job from the manual
setup exists, delete it: the live connector replaces it.

The heartbeat carries the connector's version; when it is older than the one the
website hands out (`tally_import.CONNECTOR_VERSION`, kept equal to `VERSION` in
`madio_tally_connector.py` by a test) Finance → Tally says so in red. Raise both
together when the connector changes.

**Update connector** (Finance → Tally, once a key exists) downloads the same setup
with no key in it: run on the Tally computer it installs the newest connector and
keeps the key already in `tally_connector.ini`. It needs only the Cashbook view
grant. **Set up again** makes a new key (Cashbook approve: admin / accountant), for
a new computer or a key that may have leaked.

Connector 2.2 reads Tally's answer whatever its encoding (UTF-8, UTF-16 with or
without a byte-order mark, older Windows text), drops references to characters
XML forbids (`&#4;`, half an emoji) and text after the last tag, and an empty or
non-XML answer is reported as such, with the request's name. 2.0 stopped the
whole refresh with "not well-formed (invalid token): line 1, column 0" on such
an answer.

The website copy comes from `tools/tally_connector` at every frontend build
(`frontend/scripts/copy-tally-connector.js`, run by `npm run build`). It is not
committed twice.

## Setting it up by hand (once, on the Tally computer, about 15 minutes)

1. **Enable Tally's XML server.** TallyPrime: Help (F1) → Settings →
   Connectivity → *Client/Server configuration* → TallyPrime acts as **Both**
   (or Server), Port **9000**. Tally.ERP 9: F12 → Advanced Configuration →
   same settings. Restart Tally and keep the company open.
2. **Install Python 3.9 or newer** from python.org. Tick *Add Python to PATH*.
3. **Copy the connector** folder `tools/tally_connector` from this repository
   to the computer, e.g. `C:\MADIO\tally_connector`.
4. **Get a connector key.** In the CRM: Finance → Tally → **Generate
   connector key** (needs cashbook approve rights). It is shown once; a new
   key switches off the old one.
5. **Settings.** Copy `tally_connector.example.ini` to `tally_connector.ini`
   and fill in `connector_key` and `company` (the company name exactly as in
   Tally). Keep this file private.
6. **Test.** In that folder: `python madio_tally_connector.py --check`.
   It should report *Tally OK* and *CRM OK*.
7. **First refresh.** `python madio_tally_connector.py --once`, then check
   Finance → Tally → Import log and Inventory → Tally vs CRM stock.
8. **Keep it running.** Double-click `install_windows.bat` in that folder (it
   uses the `tally_connector.ini` beside it), or start
   `pythonw madio_tally_connector.py --live` from the Startup folder yourself.
   The older way (Task Scheduler running `--once` every 15 minutes) still works,
   but the CRM then shows no online / offline status.

The connector writes `tally_connector.log` next to itself.

## Good to know

- Tally's XML field names differ a little between TallyPrime releases and
  Tally.ERP 9, and with custom TDLs. The connector reads the common layouts.
  This connector has only been tested against sample Tally XML, not your
  live Tally yet, so check the import log after the first run. If a field
  (e.g. part number or HSN) comes through empty, send a sample of Tally's
  export and the parser can be adjusted.
- GST ledgers are recognised by name (CGST/SGST/UTGST/IGST, Central/State/
  Integrated Tax).
- Re-sending is always safe: stock, ledgers, invoices and receipts are
  matched to what already arrived.

Code: `tools/tally_connector/madio_tally_connector.py` (connector, `--live`),
`install_windows.bat` / `uninstall_windows.bat` (one file each: a batch file
that runs the PowerShell after it), `backend/tally_import.py` (validation,
matching, `live_status`), "Tally → CRM" block in `backend/server.py`
(`POST /api/tally/ingest`, `POST /api/tally/heartbeat`, connector key, import
log, `POST /finance/tally/sync-now`, `GET /finance/tally/balances`,
`GET /finance/tally/purchases`, `/inventory/tally-compare`,
`/inventory/{sku}/accept-tally-qty`). Screen: `TallyConnectorPanel`,
`finance/TallyBalancesPanel`.
Tests: `test_tally_import.py`, `test_tally_connector.py`, `test_tally_live.py`.

## CRM → Tally: invoices and receipts

Finance users queue issued sales invoices and customer receipts in the CRM
(Finance → Wallets & Cashbooks → Tally → **Send invoices and receipts to
Tally**). On its next run the connector collects them, posts each to the local
Tally and reports what Tally answered. The CRM never reaches into the office:
the connector only makes outgoing calls.

**Turn it on (once):**
1. In the CRM, fill in **Ledger mapping**: the Tally ledgers for sales (one
   default, optionally one per GST rate), output CGST / SGST / IGST, round-off,
   and the bank/cash ledger receipts go to (optionally one per payment mode).
   Names must match the ledgers in your Tally company exactly.
2. In `tally_connector.ini` set `push_to_tally = yes`.
3. Queue a few invoices from a recent date, run `python madio_tally_connector.py --once`,
   and check the outbox list: each line shows Tally's own answer.

**What goes across**

| CRM | Tally |
|---|---|
| Issued invoice (Sent / Paid) | Sales voucher, accounting view: customer Dr total; sales ledger(s), output GST and round-off Cr; bill reference = invoice number (New Ref). |
| Receipt (money in) | Receipt voucher: bank/cash ledger Dr, customer Cr, against the invoice (Agst Ref) or on account. |
| The customer, first time | Ledger under Sundry Debtors (skipped when the pull already found the customer's ledger in Tally). |

**Safety rules built in**
* Amounts are computed in whole paise; a voucher that does not balance to the paisa is refused in the CRM, never sent.
* Every voucher carries `REMOTEID = madio-crm:<invoice|receipt>:<CRM id>`. Sending again after an edit **alters** the same
  voucher; an unchanged record is not re-sent.
* When the connector reads Tally back, vouchers carrying the CRM's REMOTEID (or, from an older connector, the number of a
  CRM record already sent) are recognised and **not imported again**, so money is never counted twice.
* Drafts, cancelled invoices, invoices that came from Tally, refunds and payments out are not sent. An invoice cancelled
  after it reached Tally is flagged: cancel it in Tally by hand.
* Items are leased for ten minutes while the connector posts them; a failed item stays in the outbox with Tally's message
  and can be retried. Queueing needs the Cashbook *approve* right; every queue, retry and mapping change is in the audit log.

**Not done (decide before relying on it):** stock items are not posted with the invoice (the CRM stays the stock of
record, so Tally's stock does not move from CRM invoices); credit notes and cancellations are not sent; e-invoicing / IRN and
e-way bills are not generated. The XML follows Tally's documented import format but has **not yet been run against your
live Tally**: queue one invoice first and check it in Tally before queueing a month.

## CRM → Tally: petty cash

Approved spends and top-ups from CRM-only wallets go to Tally as Payment and Contra vouchers through the same outbox
(Finance → Tally Sync → **Send petty cash to Tally**). Wallets that follow a Tally ledger are never sent back. Setup,
what goes across and the safety rules: `docs/PETTY_CASH.md`.

## Livekeeping

Livekeeping is a mobile view of Tally: its own connector on the Tally computer syncs the company to its cloud. No public
Livekeeping API was found to read from or post to, so the CRM does not talk to Livekeeping. It runs its own live connector
beside Livekeeping's, the same way: both read the same Tally, so the two never conflict. Anything the CRM puts into
Tally appears in Livekeeping after its next sync. If Livekeeping offers a partner API later, it can be added beside this.

## Wallets (bank and cash) follow Tally
The connector also sends:
- **Bank & cash ledgers**: every ledger under Cash-in-Hand, Bank Accounts and Bank OD A/c (setting `cash_groups`) with
  its closing balance (`kind: cash_bank_ledgers`, stored in `tally_cash_ledgers`);
- **Money vouchers**: Payment, Receipt and Contra vouchers for the last `days_back` days with every ledger leg
  (`kind: money_vouchers`).

On **Finance → Tally → Bank & cash ledgers → wallets** an administrator links each Tally ledger to a Cashbook wallet:
an existing one (e.g. go-live's "B.T") or a new one named after the ledger. From then on Tally is the record for that
wallet:
- its **balance** is Tally's closing balance on every refresh;
- each voucher leg on it becomes an **entry**, updated in place on re-send and removed when the voucher is cancelled:
  a debit is money in, a credit money out; Contra (and any payment between two linked wallets) is a **Transfer**, kept
  out of P&L; a Receipt is a customer receipt;
- a supplier **Payment** whose bill reference matches one purchase order (its PO number, or the number of a vendor
  invoice attached to it) is recorded **against that PO** (paid / balance on the PO, kept out of P&L because the PO is
  the cost); other payments count as spending in P&L, under the voucher type, with Tally's party and narration in the
  remark;
- the CRM can't add, top up, spend from or delete in it ("record it in Tally"); money-request payouts, customer
  receipts banked to it, split-payment collections and manufacturer-order payouts leave no CRM entry in it (Tally's
  voucher brings the money in once). Unlinking hands the wallet back to the CRM with its entries kept.
Vouchers that only touch unlinked ledgers are skipped (the import log says so) and come in on the next refresh after
linking, within `days_back`. Petty-cash wallets not in Tally stay CRM-only.

**Counted once in P&L.** Linking keeps the wallet's earlier CRM entries (e.g. go-live's Daily Book in "B.T"), and the
connector re-sends `days_back` days, so the same payment can sit in the wallet twice: once from the CRM, once from
Tally. Company P&L, the annual report, Deal P&L and analytics spend therefore count a linked wallet's CRM entries only
up to the day before its earliest Tally entry; from that day Tally is the record (`finance_lineage.tally_overlap`).
A Tally Payment from a bank to a cash or petty-cash ledger (one listed in Tally's bank & cash ledgers, or mapped to a
petty wallet) is a **Transfer**, kept out of P&L, because the petty wallet's own spends are the cost. Company P&L
shows what it left out as `tally_overlap` (count and amount; hidden while privacy mode is on).

An installed connector picks up both kinds once its program file is updated (re-run the setup from Finance → Tally);
its settings file needs no edit (`kinds` with the old default list is read as everything).

Where: `tally_import.cash_bank_ledger` / `money_voucher` / `cash_moves`, `server._ingest_cash_bank_ledgers` /
`_ingest_money_vouchers` / `_po_for_bills`, `GET /finance/tally/cash-ledgers`, `POST /finance/tally/cash-ledgers/link`
(admin), `_refuse_tally_wallet`; connector `money_request` / `parse_money`; screen `components/finance/TallyWalletsPanel.jsx`.
Tests: `backend/tests/test_tally_wallets.py`.
