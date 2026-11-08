# WhatsApp Business Cloud API

Not live for any tenant yet — this documents what is built, credential-gated
and fully tested, and exactly what is still missing before a CRM user can
work a WhatsApp conversation end to end. See "What's not built yet" below
before telling anyone this is a working inbox.

## What exists today (Phase 1)

**Outbound** (`backend/notifications.py`): `notify(db, user, event, to=..., ...)`
sends a templated text message over the Cloud API (`WHATSAPP_TOKEN` +
`WHATSAPP_PHONE_ID`), logs every attempt to `notification_logs` (`Sent` /
`Failed` / `Not sent` — never silently nothing), and — only on a real `Sent`
— also writes the message into `whatsapp_messages` (`direction: "outbound"`,
the Cloud API's own message id, `status: "sent"`) so the raw thread is
bidirectional, not inbound-only. The HTTP call itself runs off the event loop
(`asyncio.to_thread`) so it never blocks the request that triggered it (a
quote created, a payment cleared, …). `WhatsAppButton` (click-to-chat,
`wa.me` links) is a separate, older path — it never calls the Cloud API, and
logs to `notification_logs` only (`log_manual_click`, status "Opened in
WhatsApp"). Neither path sends media yet.

**Inbound** (`backend/server.py`, "WhatsApp Cloud API webhook"):
`GET /api/webhooks/whatsapp` is Meta's one-time verification handshake
(`WHATSAPP_VERIFY_TOKEN`). `POST /api/webhooks/whatsapp` receives message and
status-update deliveries:

- fails closed — no `WHATSAPP_APP_SECRET` or no default tenant
  (`WHATSAPP_TENANT_ID`) means the webhook answers 503, nothing is stored;
- every delivery's `X-Hub-Signature-256` is verified (`hmac.compare_digest`)
  against the raw body before any of it is trusted — a bad or missing
  signature is a 401, a body over 1 MB is a 413, invalid JSON is a 400;
- **retry-safe**: Meta redelivers anything that doesn't answer 2xx. A message
  already on file (same tenant + Cloud API message id — a unique index) is
  silently skipped on replay, never duplicated;
- **media-aware on receipt**: an inbound image/document/audio/video/sticker
  records its `media_type`, `media_id`, `media_mime_type` and caption — but
  nothing downloads the bytes yet (see below);
- **status updates** (`sent`/`delivered`/`read`/`failed`) are applied to the
  matching outbound message by its Cloud API id;
- **multi-tenant ready**: `WHATSAPP_TENANT_ID` is the deployment's default
  tenant; a second tenant's own WhatsApp number is registered against its own
  `phone_number_id` (`POST /api/whatsapp/numbers`, admin-only — see below) and
  every delivery for that number routes there instead, without touching the
  env var. The Cloud API gives Meta no way to know which tenant a request is
  for — resolving it by `phone_number_id` (itself effectively a shared secret,
  Meta signature aside) is the same shape as how the Tally connector resolves
  a tenant from its connector key.

**WhatsApp Numbers admin API** (`/api/whatsapp/numbers`, admin-only, tenant-scoped
list/add/delete): registers a tenant's own `phone_number_id` so the webhook
can route to it. A `phone_number_id` can only ever belong to one tenant
(enforced by a unique index and checked on add) — the webhook has to resolve
one unambiguous owner for every delivery.

**Where it's visible today**: `GET /api/journey/{phone}` includes
`whatsapp_messages` for that number — but nothing in the frontend renders
it yet. There is no Inbox page, no conversation/thread model (only a flat
message list per phone number), no assignment, no status (open/pending/
resolved), and incoming messages are not matched to a customer or lead
beyond this raw phone-string lookup.

All of the above is tested: `backend/tests/test_whatsapp_cloud_api.py`
(send, webhook verify/signature/size/malformed, dedup on replay, media
capture, status updates, multi-tenant routing, the numbers admin API —
including tenant isolation and admin-only gating) and
`backend/tests/test_whatsapp_click.py` (click-to-chat logging).

## What's not built yet

The CRM Inbox module, a conversation/thread model (status, assignment,
unread count), automatic customer/lead matching and linking, media download
and outbound media send, convert-to-lead / follow-up-task / quote-sharing
from a conversation, historical `.txt` import, and the AI-readiness fields.
These are later phases of the same feature, not this document's subject —
ask for the current plan rather than assuming any of it exists.

## Setting it up

1. **Meta side**: create a Meta App (type "Business"), add the WhatsApp
   product, and either use the test number Meta provides or add your own
   verified number. Note the **Phone number ID**, the **App Secret** (App
   Settings → Basic), and generate a **permanent access token** (System User
   with `whatsapp_business_messaging` permission — a temporary token from the
   Graph API Explorer expires in 24 hours and is not suitable for a live
   deployment).
2. **Render**: set `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_APP_SECRET`
   and `WHATSAPP_TENANT_ID` (this deployment's default tenant id — Admin →
   Business Settings shows it) on the service (`render.yaml` declares these as
   `sync: false`, i.e. set manually in the dashboard, never committed). Choose
   your own `WHATSAPP_VERIFY_TOKEN` (any string) and set it too.
3. **Meta webhook config** (App → WhatsApp → Configuration): Callback URL
   `https://<api host>/api/webhooks/whatsapp`, Verify token = the same
   `WHATSAPP_VERIFY_TOKEN`. Subscribe to the `messages` field (this also
   delivers status updates).
4. **A second tenant's own number**: once that tenant exists, an admin signed
   into it calls `POST /api/whatsapp/numbers` with that number's
   `phone_number_id` (there is no UI for this yet — Phase 1 is backend-only).
5. **Test it**: send a WhatsApp message to the business number, confirm it
   lands in `whatsapp_messages` (e.g. via `GET /api/journey/{phone}`), then
   trigger a `notify(..., channel="whatsapp")` call (a quote-created
   notification, for example) and confirm the reply is marked `Sent` and
   appears in the same collection as an outbound row.

**Do not consider this "live"** until every step above has actually been
done with real Meta credentials against a real number, and an end-to-end
message has been sent and received through it — not merely that the code
is deployed.

## Environment variables

| Variable | Required for | Notes |
|---|---|---|
| `WHATSAPP_TOKEN` | outbound send | Meta permanent access token |
| `WHATSAPP_PHONE_ID` | outbound send | the Cloud API phone_number_id sends go out from |
| `WHATSAPP_VERIFY_TOKEN` | inbound webhook | any string; re-entered in Meta's webhook setup |
| `WHATSAPP_APP_SECRET` | inbound webhook | Meta App Secret; verifies every delivery's signature |
| `WHATSAPP_TENANT_ID` | inbound webhook | this deployment's default tenant; other tenants register their own number instead |

## Database

Both collections are in `tenancy.TENANT_COLLECTIONS` and go through
`tenancy.scope`/`tenancy.stamp` like every other tenant collection, with two
reviewed exceptions in `tests/test_tenant_scope_audit.py`: the webhook's own
`phone_number_id` → tenant lookup, and the numbers-API's global uniqueness
check — both have to see across tenants by design, the same way the Tally
connector key does.

- `whatsapp_messages`: `id`, `tenant_id`, `phone`, `direction`
  (`inbound`/`outbound`), `text`, `media_type`/`media_id`/`media_mime_type`/
  `media_caption` (inbound only so far), `wa_message_id`, `status`
  (`received`/`sent`/`delivered`/`read`/`failed`), `created_at`,
  `by_user` (outbound only).
- `whatsapp_numbers`: `id`, `tenant_id`, `phone_number_id`, `display_phone`,
  `label`, `created_at`.

### Indexes (created automatically at startup; see `server.py`'s `startup()`)

- `whatsapp_messages`: unique `(tenant_id, wa_message_id)` where
  `wa_message_id` is a non-empty string — the retry-safety guard; plus
  `(tenant_id, phone, created_at)` for the per-number thread query.
- `whatsapp_numbers`: unique `phone_number_id` — one tenant per number.

No manual migration is needed: these are created idempotently on every
backend start, the same as every other index in this codebase.
