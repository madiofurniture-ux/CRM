# WhatsApp Business Cloud API

Not live for any tenant yet — this documents what is built, credential-gated
and fully tested, and exactly what is still missing before a CRM user can
work a WhatsApp conversation end to end. See "What's not built yet" below
before telling anyone this is a working inbox.

## What exists today (Phases 1–4)

**Outbound** (`backend/notifications.py`): `notify(db, user, event, to=..., ...)`
sends a templated text message over the Cloud API (`WHATSAPP_TOKEN` +
`WHATSAPP_PHONE_ID`), logs every attempt to `notification_logs` (`Sent` /
`Failed` / `Not sent` — never silently nothing), and — only on a real `Sent`
— also writes the message into `whatsapp_messages` (`direction: "outbound"`,
the Cloud API's own message id, `status: "sent"`) so the raw thread is
bidirectional, not inbound-only. If that phone number already has an Inbox
conversation, the message is also stamped with that `conversation_id` and
the conversation's `last_message_at`/`last_message_text` are updated, the
same fields `POST /whatsapp/conversations/{id}/messages` sets — so a
quote-created or payment-cleared notification shows up in the Inbox thread
itself, not only in `GET /journey/{phone}`. `notify()` never creates a
conversation: an outbound-only CRM notification to a number nobody has ever
messaged in from is not a WhatsApp conversation. The HTTP call itself runs
off the event loop (`asyncio.to_thread`) so it never blocks the request that
triggered it (a quote created, a payment cleared, …). `WhatsAppButton`
(click-to-chat, `wa.me` links) is a separate, older path — it never calls
the Cloud API, and logs to `notification_logs` only (`log_manual_click`,
status "Opened in WhatsApp"). Neither path sends media yet.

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

**Conversations (Phase 2)**: every inbound message opens or reuses a thread
in `whatsapp_conversations` (one per phone number per tenant). The *first*
message from a number runs it through the same matching discipline the rest
of the CRM uses (`relations.customer_by_phone` — exactly one customer with
that number, never a guess among several): a match links `customer_id`;
failing that, a lead matched the same way links `lead_id`; failing that, a
**Visitor** is created (`source: "WhatsApp"`, `division` left blank — never
guessed) and `visitor_id` is set. Every later message from the same number
reuses that conversation as-is — matching never re-runs, so a person's
manual link or unlink always wins. `backend/server.py`'s conversation API
(all tenant-scoped, `whatsapp` module permission):

| Route | What it does |
|---|---|
| `GET /api/whatsapp/conversations` | List, filterable by `status`, `assigned_to`, `division`, `search` (name or phone) |
| `GET /api/whatsapp/conversations/{id}` | The thread (its messages) plus the conversation record — opening it marks it read (`unread_count` → 0) |
| `PUT /api/whatsapp/conversations/{id}` | Set `status` (open/pending/resolved), `assigned_to`, `division` |
| `PUT /api/whatsapp/conversations/{id}/link` | Point it at a `customer_id`, `lead_id` and/or `project_id` by hand |
| `PUT /api/whatsapp/conversations/{id}/unlink` | Clear every link (back to just a phone number) |
| `POST /api/whatsapp/conversations/{id}/messages` | Send a free-form reply (text only so far) |
| `POST /api/whatsapp/conversations/{id}/convert-to-lead` | Make the enquiry a lead and link the conversation to it (`{name}` optional) |
| `POST /api/whatsapp/conversations/{id}/tasks` | Add a follow-up task (`title`, `due_date`, `due_time`, `remind_minutes`, `assigned_to`, `priority`, `notes`) |

A conversation's own `phone` is its thread identity, not a display copy —
linking it to a customer does **not** overwrite `phone` with the customer's
own number (that would break matching future messages from the real
WhatsApp number); only `contact_name` follows the linked record, the same
"live copy" relations.py already gives leads/calls/visitors.

**Actions from a conversation (Phase 4)** — both need the `whatsapp` edit
grant *and* the other module's own create grant (`leads` / `tasks`); the
Inbox hides a button the person couldn't use:

- **Make lead** (`convert-to-lead`). Pressing it twice gives the same lead.
  A conversation already on a lead returns that lead. An unknown number's
  Visitor goes through the normal `visitor_to_lead` conversion (so it needs
  the `visitors` edit grant too, the Visitor is marked Qualified with
  `converted_lead_id`, and the name typed here replaces "WhatsApp 1234" on
  it). Anything else — a known customer asking about something new, or an
  unlinked thread — adopts the one lead already on that number, or makes a
  new one (`source: "WhatsApp"`, on the conversation's customer, its
  division only if a person set one). The conversation is then linked to the
  lead, and to the customer the lead belongs to.
- **Follow-up** (`tasks`). An ordinary task: it shows in Tasks, Daily
  Planner and Work Scheduler, and pops up as a reminder when it has a time.
  It carries the conversation's `customer_id` / `project_id` / `division`,
  points at its lead (`ref_type: "lead"`, else the project), is assigned to
  whoever the conversation is assigned to unless told otherwise, and keeps
  `whatsapp_conversation_id`. Its category is never "Follow-up": that one
  task per lead belongs to the lead's own follow-up date
  (`_sync_lead_followup_task`) and would be rewritten by it.

Both are written to the activity trail (`record_activity`, entity
`whatsapp_conversation`, actions `convert` / `task`).

**WhatsApp Inbox (Phase 3)**: `frontend/src/pages/WhatsAppInbox.jsx`
(`/whatsapp`, nav: Sales → WhatsApp Inbox), gated by the `whatsapp` Role
grant like any other module — a Role Manager row now exists for it. A
WhatsApp-style two-pane layout (mirrors `Discussions.jsx`'s DM view): a
conversation list on the left (search, status/division/assigned-to filters,
unread badges), a thread panel on the right (bubbles, a reply box, a
status/assign bar, and a Link panel that switches between "Customer /
Project" — via the existing `CustomerProjectPicker` — and "Lead" — a small
inline name/phone search, since no generic lead picker exists elsewhere in
the app yet). Both panes poll every 15s, same as Discussions; there is no
websocket anywhere in this codebase. Responsive: below `sm` only one pane
shows at a time, with a back chevron to return to the list — the fixed
two-column layout this was modeled on doesn't fit a phone screen.

**Where it's visible today**: the Inbox page above, plus
`GET /api/journey/{phone}`'s existing `whatsapp_messages` array (now each
message also carries `conversation_id`). The customer/lead 360 pages
themselves do not yet surface a conversation's thread inline — open it from
the Inbox, or follow a conversation's own "Open →" link to the linked
record.

All of the above is tested: `backend/tests/test_whatsapp_cloud_api.py`
(send, webhook verify/signature/size/malformed, dedup on replay, media
capture, status updates, multi-tenant routing, the numbers admin API, and
`notify()` attaching to — never creating — an existing conversation),
`backend/tests/test_whatsapp_conversations.py` (matching priority,
re-match-never-runs-twice, tenant isolation, list/detail/update/link/unlink/
reply, permission gating, the contact-name-follows-whichever-record-is-
actually-linked regression, and the Phase 4 actions: convert once / for a
known customer / adopting an existing lead, the follow-up task's links, and
both staying inside the tenant and the Role), and `backend/tests/test_whatsapp_click.py`
(click-to-chat logging). The frontend has no automated tests yet (no test
runner wired to this page) — verified by hand against a local server:
webhook-seeded messages matching a lead and opening new Visitors, list
filters, read-on-open, status/assignment changes, linking to a lead
(and the display name correctly following it), the phone-width
single-pane layout, and the Make lead / Follow-up panels (blank name
refused, lead made once, task saved with its reminder).

## What's not built yet

Media download and outbound media send, sharing a quotation or invoice
from a conversation (it needs the document send), linking a conversation
to a quotation, historical `.txt` import, the
AI-readiness fields, and showing a conversation's thread inline on the
customer/lead 360 pages. The outbound bridge added in Phase 4 only fires
for `notify()` (templated CRM events sent over the whatsapp channel) —
`WhatsAppButton`'s click-to-chat path still never touches `whatsapp_messages`
or a conversation at all. These are later phases of the same feature — ask
for the current plan rather than assuming any of it exists.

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

All three collections are in `tenancy.TENANT_COLLECTIONS` and go through
`tenancy.scope`/`tenancy.stamp` like every other tenant collection, with two
reviewed exceptions in `tests/test_tenant_scope_audit.py`: the webhook's own
`phone_number_id` → tenant lookup, and the numbers-API's global uniqueness
check — both have to see across tenants by design, the same way the Tally
connector key does. Writes the webhook makes on its own (opening a
conversation, creating a Visitor) run as a synthetic system user
(`_whatsapp_system_user`, same shape as `_tally_connector_user`) scoped to
the tenant the delivery was resolved to — no person is signed in for an
inbound message.

- `whatsapp_messages`: `id`, `tenant_id`, `phone`, `conversation_id`,
  `direction` (`inbound`/`outbound`), `text`, `media_type`/`media_id`/
  `media_mime_type`/`media_caption` (inbound only so far), `wa_message_id`,
  `status` (`received`/`sent`/`delivered`/`read`/`failed`), `created_at`,
  `by_user` (outbound only).
- `whatsapp_numbers`: `id`, `tenant_id`, `phone_number_id`, `display_phone`,
  `label`, `created_at`.
- `whatsapp_conversations`: `id`, `tenant_id`, `phone` (the thread's own
  identity — never touched by relations.py's "live copy" propagation),
  `contact_name`, `status` (open/pending/resolved), `assigned_to`,
  `division`, `customer_id`/`lead_id`/`project_id`/`visitor_id`,
  `unread_count`, `last_message_at`, `last_message_text`, `created_at`.
  Registered in `relations.DISPLAY` (live, name only — see above) so
  `relations.link()` fills `customer_id` from a linked lead/project and
  `propagate_customer()` keeps `contact_name` current.

### Indexes (created automatically at startup; see `server.py`'s `startup()`)

- `whatsapp_messages`: unique `(tenant_id, wa_message_id)` where
  `wa_message_id` is a non-empty string — the retry-safety guard; plus
  `(tenant_id, phone, created_at)` and `(tenant_id, conversation_id, created_at)`
  for the per-number and per-conversation thread queries.
- `whatsapp_numbers`: unique `phone_number_id` — one tenant per number.
- `whatsapp_conversations`: unique `(tenant_id, phone)` — one thread per
  number per tenant, race-safe against a webhook retry opening a second one;
  plus `(tenant_id, status, last_message_at)` for the Inbox list query to come.

No manual migration is needed: these are created idempotently on every
backend start, the same as every other index in this codebase.
