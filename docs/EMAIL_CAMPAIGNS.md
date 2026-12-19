# Email campaigns (architects, designers, builders)

Menu: Sales → Email Campaigns (`/email/campaigns`, `pages/EmailCampaigns.jsx`). Backend: `backend/email_campaigns.py`
(rules, no I/O), `backend/brevo_client.py` (the Brevo calls), server.py "Email campaigns". Tests:
`backend/tests/test_email_campaigns.py`.

## Who can use it

Admin and promoters only (`_is_promoter`: role admin, or the Partner analytics special access), the same people as the
Promoters' meeting. It is not a Role grant: a campaign goes out in the company's name to people we work with. Settings
(daily limit, footer, the customers switch) are admin only.

## What goes out

Only what a promoter typed (subject, preview line, heading / text / picture / button / line blocks) plus each person's
first name through Brevo's `{{ contact.FIRSTNAME }}`. There is no merge field for any price, landing price, cost,
margin, discount or cash amount, and `email_campaigns.problems` refuses typed words about landing prices, cost price,
margin, cash and dealer / net rates (the owner's Dec 16 rule). Links and pictures must be https. The footer carries the
company name, the postal address from Settings and Brevo's unsubscribe link (`{{ unsubscribe }}`).

## Audience

Architects-list rows of type Architect, Designer and Builder (Vendors never), optionally limited to areas (matched
against `location`). Customers and leads can be added only after the admin turns on "Allow campaigns to customers and
leads" in Settings: they get marketing email only once MADIO is sure they agreed. One email per address; addresses on
the opt-out list (`email_optouts`) are always left out. The screen shows the count, why others were left out and a
few names before sending.

## Sending

1. Draft → Preview (rendered in a sandboxed frame) → Send test (one copy to the person's own CRM email, Brevo
   transactional `/smtp/email`).
2. Send… shows a confirm screen with the count; the server re-counts and refuses if the audience changed
   (`expected_count`). The confirm is the promoter's own yes; nothing is sent from a schedule or by anyone else.
3. The recipients are snapshotted into `email_campaign_recipients`. The dispatch loop (`_maybe_run_email_campaigns`,
   every 15 s) hands Brevo one part at a time: a Brevo list in the "MADIO CRM" folder, contacts upserted onto it, one
   Brevo email campaign, `sendNow`.
4. Daily limit (`daily_cap`, default 300 = Brevo free plan; test sends count): a bigger list goes out over the next days
   on its own. A failed part puts its people back in the queue and the campaign shows "Needs a retry". "Stop the rest"
   cancels the parts not yet handed to Brevo.

## Kit cards

A "Kit card" block shows one Published furniture kit (Architect Studio → Kits): the kit's first product picture, its
name, flat type, range and number of pieces, a short description, an optional line typed for the campaign and, only
when "Show the kit price" is ticked, the kit's selling price before GST. Never landing cost, margin, discount or
supplier: the card is built from a whitelist (`email_campaigns.email_kit`) and the typed line goes through the same
private-words check as the rest of the email.

The button opens the reader's own architect portal link (docs/STUDIO_PORTAL.md) at that kit (`/sp/<token>?kit=<id>`),
so Brevo's click report shows which architect opened which kit, and the portal link's views count goes up too.
How it works:
- Kit cards go to architects and partners only (customers and leads have no portal link).
- On the send screen, architects without an active portal link are counted. Sending makes a 90-day link for each,
  with the usual 10% referral share, only after the promoter's yes there; each shows on the architect's page and can
  be switched off.
- Each link reaches Brevo as the contact attribute `MADIO_PORTAL` (made in Brevo on the first kit-card send); the
  email's button is `{{ contact.MADIO_PORTAL }}?kit=<id>`, so no link sits in the shared email body.
- The picture is `GET /api/public/email/kit-picture/<tenant>/<kit>/<signature>.jpg`: no sign-in (mail apps can't sign
  in), signed with the server's JWT_SECRET so only addresses the CRM wrote work, 600 px JPEG, Published kits only.
  Changing JWT_SECRET (for example on a server move) breaks pictures in emails already sent.
- Needs `PUBLIC_APP_URL` (the CRM's address, e.g. https://crm.madio.in) on the server; without it the editor says
  so and the send waits. The picture address uses `PUBLIC_API_URL` if set, else Render's own `RENDER_EXTERNAL_URL`.

How the big CRMs do it: Salesforce Marketing Cloud uses content blocks and Einstein product recommendation blocks
that are filled per subscriber when the email is sent, with click tracking per link; Dynamics 365 Customer Insights
Journeys uses reusable content blocks and personalised dynamic text and links from the contact record. Here the card is
a block, and the per-person part is the portal link held on each Brevo contact.

## Opens, clicks, unsubscribes

Brevo's marketing webhook posts to `POST /api/public/email/brevo-events/{BREVO_WEBHOOK_SECRET}`. Events move a
recipient forward only (delivered → opened → clicked); unsubscribe, spam complaint and hard bounce also add the address
to `email_optouts`. "Read Brevo totals" pulls Brevo's own per-campaign totals when events aren't set up.

## Set-up (owner's steps, nothing here is paid)

1. Make a free Brevo account (brevo.com) with the company email.
2. Senders, domains & dedicated IPs → Domains → add madio.in and add the DNS records Brevo shows (DKIM, DMARC, Brevo
   code) in Cloudflare DNS. Then add a sender such as sales@madio.in.
3. SMTP & API → API keys → generate a key.
4. On Render (live service) add: `BREVO_API_KEY`, `BREVO_SENDER_EMAIL` (the verified sender), `BREVO_SENDER_NAME`
   (e.g. MADIO), optional `BREVO_REPLY_TO`, and `BREVO_WEBHOOK_SECRET` (any long random text).
5. Brevo → Settings → Webhooks → Marketing → add
   `https://<api host>/api/public/email/brevo-events/<BREVO_WEBHOOK_SECRET>` with delivered, opened, clicked, hard
   bounce, soft bounce, unsubscribed and spam ticked.

## Not built yet

Scheduled sends, A/B subjects, an email timeline on the architect page, a Role grant for marketing staff, saved
templates, picture upload (paste an https link for now), Brevo's paid automation, a picked cover picture per kit
(cards use the kit's first product picture).
