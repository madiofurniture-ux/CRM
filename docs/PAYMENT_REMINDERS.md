# Payment reminders

Accounts Desk → **Payment reminders** lists who to remind about money owed **today**, each with a message already
written for where the payment stands. One tap on **WhatsApp** opens your own WhatsApp with the message ready (you
press send) and records the reminder; **Called** records a phone call instead. Either way the next reminder for that
payment comes round on its own.

## What is reminded about
- Issued invoices (not Draft or Cancelled) with a balance. Due on the invoice's due date, else on its invoice date.
- Project payments with an amount pending and a next payment date (only for those who may see project money).
- Not sales-order balances: an order's balance usually falls due on delivery, which the order doesn't record.

## The rhythm (Settings ⚙ on the panel, administrator)
| Setting | Default | Meaning |
|---|---|---|
| Days before due | 3 | a friendly heads-up this many days before |
| Then every | 7 days | while it stays overdue (also the gap after any reminder) |
| At most | 6 | reminders for one due date; a new due date (next instalment) starts afresh |

The wording follows the age: due soon → due today → overdue (1–30 days) → over 30 days (firmer). The panel's
"All upcoming" shows every payment near or past its due date, including those reminded recently ("Reminded 3 days ago").

## Automatic sending
"Send them automatically on WhatsApp each morning" sends the day's reminders at 10:00 IST through WhatsApp Business
(`run_payment_reminders`, run from the server's background loop once a day). It does nothing until WhatsApp Business is
connected (`WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`; docs/WHATSAPP.md). WhatsApp only lets a business message someone
who hasn't written in the last 24 hours with an **approved template**, which isn't built yet, so most automatic sends
would be refused until it is: a refused send is logged as failed and doesn't count as a reminder.

## Where
`backend/payment_reminders.py` (rules: `owed`, `plan`, `message`, `clean_settings`), "Payment reminders" block of
`server.py` (`GET /payment-reminders`, `POST /payment-reminders/sent`, `PUT /payment-reminders/settings`,
`run_payment_reminders`), collection `payment_reminder_log`, settings key `payment_reminders`. Access: the company-wide
receipts grant, as Outstanding and the Accounts Desk. Screen: `components/finance/PaymentReminders.jsx` on
`pages/AccountsHome.jsx`. Tests: `backend/tests/test_reminders_and_feedback.py`, `PaymentReminders.test.jsx`.
