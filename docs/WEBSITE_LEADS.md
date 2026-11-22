# Website leads

Enquiries from the company's own website forms arrive in **Leads** with source **Website**, posted server to server.

## How it works

- **Key.** An admin generates it in Business Settings → Website leads (`POST /api/leads/website-key`). The key
  (`mwl_…`) is shown once; only its SHA-256 hash and a 10-character prefix are stored (`website_lead_keys`).
  Issuing a new key revokes the old one; "Stop key" (`DELETE /api/leads/website-key`) revokes without a new one.
- **Intake.** The website's server (never the browser) posts JSON to `POST /api/public/website-leads` with the
  header `X-Website-Key`. The company comes from the key record, never from the request (same model as the Tally
  connector key). At most 60 enquiries per key per hour (429 after).
- **Payload** (`backend/website_leads.py`, every field trimmed and capped, unknown keys dropped):
  `name`*, `phone`*, `phone_country_code` (default +91), `email`, `location`, `division` (website words such as
  "Doors & Windows" map to D&W / Furniture / MAP), `interest`, `project_type`, `project_stage`, `role`,
  `timeline`, `openings`, `message`, `form`, `page`, `submission_id`, and `tracking` (only `utm_*`, `gclid`,
  `gbraid`, `wbraid`).
- **Result.** `{lead_id, created}`.
  - No open lead on that number in that division: a new lead (stage per the workflow, Reference = the ad
    campaign, else "Website: <form>", Requirement = interest · stage, the whole enquiry in Remarks and the log).
    Stage automations and starter flows run as for any new lead.
  - An open lead on that number in that division: a "New website enquiry" note on it, no duplicate.
  - The same `submission_id` again: the first answer, nothing written (`website_lead_log`).
  - 401 bad / revoked key, 422 no name or an invalid phone, 429 rate limit. The website keeps its own backup
    copy (Google Sheet) whatever the answer.
- **Log.** `website_lead_log` keeps one row per enquiry (lead, new or note, form, campaign); the last 20 show on
  the Business Settings panel.

## Setting it up

1. Business Settings → Website leads → Generate key. Copy it.
2. In the website's hosting (Vercel → Settings → Environment Variables) set `CRM_LEAD_KEY` to the key and
   `CRM_API_URL` to the CRM API address (the Render service, e.g. `https://madio-crm-api.onrender.com`), then
   redeploy the website.
3. Send a test enquiry and check it under Leads and in the panel's "Latest website enquiries".
