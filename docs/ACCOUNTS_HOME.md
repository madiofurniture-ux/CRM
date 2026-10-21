# Accounts Desk: the accounts team's home screen

**Code:**
- `backend/accounts_desk.py` (pure calculations);
- `GET /api/accounts/desk` in `server.py` ("Accounts desk" block);
- `frontend/src/pages/AccountsHome.jsx`;
- `Home` in `App.js`.

**Tests:** `backend/tests/test_accounts_desk.py`.

## Who sees it

- `/` opens the Accounts Desk for a person with Tax Invoices or Wallets & Cashbooks who either has no Dashboard, or
  sells nothing (no Leads and no Quotes). Everyone else keeps the company dashboard.
- It is also in the menu: Accounts → **Accounts Desk** (`/accounts`).
- The phone's Home tab opens it too.

## What it shows

Each section is filled only when the person may see that information on its own screen. Otherwise the server sends
`null`, never an error.

| Section | Source | Who |
|---|---|---|
| Owed to us, "who owes the most", ageing | Orders with a balance, plus invoices not raised against an order (counted once, as on Outstanding); cancelled orders, Draft and Cancelled invoices left out | Sales / Tax Invoices / Cashbook view on **all records** (same rule as Outstanding) |
| Receipts due today, overdue, due this week | Invoices with a due date and a balance; projects with a next payment date and money pending | as above; project payments also need the Projects grant and project financials |
| Received today | Payments In dated today | as above |
| Money requests | Waiting on you, to review, approved and waiting to be paid (same counts as Money Requests) | everyone, own scope as on Money Requests |
| Wallets | Active cashbooks, lowest first; "low" under 20% of an imprest limit or below zero; hidden in privacy mode | Cashbook view |

## Fewer refused screens for accounts (and every Role)

The production log showed the accounts login refused (403) on Home, Stock, Stock Ledger, Inventory Analytics,
Purchase Orders, Manufacturer Orders, Site Survey, Quotes and a lead's files. Its menu was built from its old page list, while
the server checks its Role.

- **Menu entries now need the Role's grant for the data they load** (`PAGE_MODULES` in `context/AuthContext.jsx`):
  - stock pages: Inventory;
  - Site Survey, Quote Follow-ups, Quote Builder and Pipeline: Quotes;
  - Outstanding: Sales, Tax Invoices or Cashbook.
- **The company dashboard is not requested by a Role without all-records access to a report module.**
  `canCompanyWide`, the same rule as the server's `company_wide`.
- **Screens no longer load lists the Role cannot open:**
  - the files panel needs the Documents grant;
  - the Money Request form's links need Projects / Sales / Purchase Orders / Quotes;
  - Purchase Orders needs Sales and Projects for its pickers.

No access was added to any Role. Narrowing the menu never grants anything: every route still checks.
