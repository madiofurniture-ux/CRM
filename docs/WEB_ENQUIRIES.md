# Website enquiries into leads (2026-12-19)

**Where:** Admin → Business Settings → **Website enquiries** (`frontend/src/components/WebEnquirySettings.jsx`).
Server: `POST /api/public/web-enquiry/{key}` (public), `GET|PUT /api/web-enquiries/settings` (admin), rules in
`backend/web_enquiry.py`.

## What it does

The company website's enquiry forms post to a private address. Each enquiry becomes:

- a **note on the open lead** already on that mobile number in that division, when there is one, so the same customer
  asking twice is still one lead; else
- a **new lead**: Source and Reference **Website**, stage New, given to the person picked in the settings, in the
  division the form names ("Interested in" / subject matched against the company's divisions; Doors/Windows,
  plaster/paint and furniture words work too), else the default division. The enquiry text, every extra form field,
  the page and any ad tags (utm_*, gclid, fbclid) go into the lead's remarks and log. The new-lead response clock and
  the lead stage automations run as for a lead typed in.

The form can post JSON or an ordinary form post (`application/x-www-form-urlencoded`), which a browser sends to
another site with `mode: "no-cors"` and no CORS set-up. Fields: `name`, `phone` (an Indian mobile; +91, 0, spaces and
dashes are fine), optional `email`, `subject`, `interestedIn`, `message`, `source`, `page`, and anything else.

## Safety

- The address holds a random key; **Make a new address** replaces it and the old one stops working at once. Switching
  the setting off stops all posts (404).
- A hidden field (`website`, `company_url` or `hp`) that a person can't see but a bot fills: such a post is dropped
  and still answered `{"ok": true}`.
- At most 5 enquiries per address (IP) in 10 minutes (429 after that).
- The answer is `{"ok": true}` whether or not the number already had a lead, so the form can't be used to look up
  customers.
- Only the admin sees the settings and the address.

## How Salesforce and Dynamics do it

| | Salesforce | Dynamics 365 | MADIO CRM |
|---|---|---|---|
| Feature | Web-to-Lead: generates an HTML form that posts to a Salesforce address with the org id | Marketing / Customer Insights forms embedded on the site; submissions create or update leads and contacts | A private address per company that any existing website form can post to |
| Duplicates | Duplicate rules can block or alert; otherwise a new lead every time | Matching rules update the existing contact / lead | Same mobile with an open lead in that division: a note on it, no second lead |
| Assignment | Lead assignment rules | Assignment rules / Sales Accelerator sequences | One person per company, plus the new-lead response alert and stage automations |
| Spam | reCAPTCHA option, daily limit of 500 | Captcha on forms | Hidden-field trap, per-address limit |
| Tracking | Campaign id field | UTM capture | utm_*, gclid, fbclid kept on the lead |

Tests: `backend/tests/test_web_enquiry.py`, `backend/tests/test_web_enquiry_api.py`,
`frontend/src/components/WebEnquirySettings.test.jsx`.
