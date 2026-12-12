# Switching on the WhatsApp Inbox: Meta Cloud API setup

MADIO chose Meta's own WhatsApp Cloud API (no reseller, no monthly fee) on 2026-11-24. The CRM side is already
built (docs/WHATSAPP.md); this is what the owner does once, in Meta and in Render, to switch it on. Plan about an
hour, plus a few days for Meta's business verification.

Nothing here is needed for the WhatsApp composer and quotation links: those use staff's own WhatsApp and already work.

## What you need first

- A **phone number for the business** that can receive an SMS or call for the code. The simplest is a number that
  is not on WhatsApp right now (a new SIM or a landline). A number already on the WhatsApp Business app can be moved
  over, but its chats on the phone stop: check Meta's current guidance before using the showroom's main number.
- The company's **GST certificate or registration papers** for business verification.
- A **website address with a privacy policy page** (Meta asks for one before the app can go live).
- A **debit / credit card** for Meta's message charges.

## 1. Meta business portfolio

1. Go to business.facebook.com and create (or open) MADIO's business portfolio.
2. Settings → Business info → **Start verification** and upload the GST papers. Until it is verified, WhatsApp
   only allows a small number of new conversations a day and the display name can't be approved.

## 2. The Meta app

1. Go to developers.facebook.com → My Apps → **Create app**. Pick the use case for WhatsApp ("Connect with
   customers through WhatsApp", or app type **Business**), and attach it to MADIO's business portfolio.
2. In the app: WhatsApp → **API Setup**. Meta gives a test number; use it to try things. Then **Add phone number**
   with the business number, the display name ("MADIO" / "MADIO Furniture") and category, and verify it with the code.
3. Note the **Phone number ID** shown beside the number (a long number, not the phone number itself).
4. App settings → Basic: note the **App Secret** (press Show). Add the privacy policy URL here too.
5. In WhatsApp Manager (business.facebook.com → WhatsApp accounts) add the **payment method**.

## 3. A token that doesn't expire

The token on the API Setup page lasts 24 hours. For the CRM make a permanent one:

1. business.facebook.com → Settings → Users → **System users** → Add, role Admin (name it "MADIO CRM").
2. **Assign assets**: the app (full control) and the WhatsApp account (full control).
3. **Generate new token** for the app, expiry **Never**, with the permissions `whatsapp_business_messaging` and
   `whatsapp_business_management`. Copy it once and keep it safe: it is a password.

## 4. Render (the CRM's server)

On the production service (`madio-crm-api`) → Environment, add:

| Variable | Value |
|---|---|
| `WHATSAPP_TOKEN` | the permanent token from step 3 |
| `WHATSAPP_PHONE_ID` | the Phone number ID from step 2 |
| `WHATSAPP_APP_SECRET` | the App Secret from step 2 |
| `WHATSAPP_VERIFY_TOKEN` | any phrase you make up, e.g. `madio-wa-2026` |
| `WHATSAPP_TENANT_ID` | MADIO's company id (Admin → Business Settings shows it) |
| `WHATSAPP_WABA_ID` | the WhatsApp Business Account ID (WhatsApp Manager → Account tools, or the app's API Setup page) |

Save; Render restarts the service. Try it on staging (`madio-crm-api-staging`) first with Meta's test number.

## 5. Tell Meta where to deliver messages

In the app: WhatsApp → **Configuration** → Webhook → Edit:

- Callback URL: `https://<the API's address>/api/webhooks/whatsapp` (Render → `madio-crm-api` shows the address).
- Verify token: the same phrase as `WHATSAPP_VERIFY_TOKEN`.
- Press Verify and save, then **Subscribe** to the `messages` field.

Finally switch the app from Development to **Live** (top of the app dashboard).

## 6. Check it works

1. From a personal phone, send "Hi" to the business number. It should appear in the CRM under WhatsApp Inbox
   within 15 seconds, matched to the customer or lead with that number (or as a new walk-in).
2. Reply from the Inbox; the phone should receive it.
3. Send a quotation from the conversation ("Send quotation") and check it arrives as a PDF.

Only after all three work is WhatsApp "live" (docs/WHATSAPP.md).

## What it costs

There is no monthly fee on Meta's own Cloud API: Meta charges per delivered message. Messages customers send are
free. Since 1 October 2026 each business number gets 1,000 free service messages (replies to a customer) a month,
then each reply is charged; a utility template (order or payment update) is charged even inside the 24-hour window.
Messages the business starts are charged by type: marketing costs the most (about Rs 1 each in India), utility and
authentication much less (about 15 paise each), as published in December 2026. Rates change; check Meta's current
rate card for India in WhatsApp Manager before turning on anything automatic. Without a payment method on the
WhatsApp account, templates can't be sent and replies past the free 1,000 may not be delivered.

## Templates and broadcasts

With `WHATSAPP_WABA_ID` set, an administrator opens **WhatsApp Campaigns → Templates**, presses **Read from Meta** to
bring in templates already made in WhatsApp Manager, or **New template** to send one for approval (usually minutes).
Press Read from Meta again to see Meta's answer. Approved templates can then be sent from the Inbox (Template button)
and in broadcasts. Start broadcasts small: Meta limits how many new people a number can message a day (it rises as
the number keeps a good quality rating), and many STOP replies or blocks lower it. Only message people who agreed to
hear from MADIO.
