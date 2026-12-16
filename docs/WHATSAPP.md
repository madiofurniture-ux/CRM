# WhatsApp Business Cloud API

Not live for any tenant yet — this documents what is built, credential-gated
and fully tested, and exactly what is still missing before a CRM user can
work a WhatsApp conversation end to end. See "What's not built yet" below
before telling anyone this is a working inbox.

## What exists today (Phases 1–5)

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
status "Opened in WhatsApp"). Neither of these two paths sends a file; files
go out from the Inbox (see "Files" below).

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
  records its `media_type`, `media_id`, `media_mime_type`, caption and (for a
  document) its file name, and the file itself is copied into file storage in
  the background (see "Files" below);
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
| `POST /api/whatsapp/conversations/{id}/messages` | Send a free-form text reply |
| `POST /api/whatsapp/conversations/{id}/media` | Send a file with an optional line of text (multipart `file`, `caption`) |
| `GET /api/whatsapp/conversations/{id}/quotations` | The quotations that may be sent into this conversation |
| `POST /api/whatsapp/conversations/{id}/quotation` | Send a quotation's PDF (`quote_id`, `caption`) |
| `GET /api/whatsapp/messages/{id}/media` | The file on a message (a customer's, or the copy of one staff sent) |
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

**Files (Phase 5)** — `notifications.py` (`send_whatsapp_file`,
`fetch_whatsapp_media`), the "WhatsApp files" block in `server.py`, tests in
`backend/tests/test_whatsapp_media.py`.

- **What a customer sends.** `GET /whatsapp/messages/{id}/media` (the
  `whatsapp` view grant, the company's own scope) returns the photo, document
  or voice note. The first time, the server asks WhatsApp for the media id's
  short-lived download address, reads it with the same token (at most
  `MAX_DOCUMENT_BYTES`, 20 MB), and keeps a copy through `storage.py`
  (`<tenant>/whatsapp/`); after that the copy is served and WhatsApp is not
  asked again. WhatsApp keeps a customer's file only for a limited time, so
  the webhook also starts that copy in the background as soon as the message
  arrives (`_whatsapp_keep_media_later`: never makes Meta's delivery wait,
  never raises; skipped when `WHATSAPP_TOKEN` is unset or file storage would
  not survive a restart). If storage cannot keep it, the file still opens,
  fetched from WhatsApp each time, for as long as WhatsApp has it; once
  WhatsApp has let go of it the answer is a 502 that says so.
- **Nothing is trusted because of its label.** A file is shown inline only
  when it is a picture or a PDF *and* its bytes really begin that way
  (`_upload_content_type`, the rule uploaded documents already follow);
  anything else — a voice note, a video, a file that is not what it claims —
  is a plain download (`_private_file_headers`: `nosniff`, never cached). The
  screen plays a voice note by handing those bytes to the audio player only.
- **Where a file is kept never leaves the server.** Message rows carry
  `media_file_url` (a SharePoint reference or a path under the private upload
  folder); the thread and `GET /journey/{phone}` return `has_file` instead
  (`_whatsapp_message_view`).
- **Attach a file to a reply** (`POST …/media`, the `whatsapp` create grant):
  a PDF, a JPG / PNG picture, an Excel (.xlsx) or a Word (.docx) file, up to
  20 MB, checked by extension *and* by how the bytes begin
  (`WHATSAPP_SEND_TYPES`). The server uploads it to WhatsApp
  (`POST /{phone id}/media`) and sends a message that points at the returned
  media id: a JPG / PNG within WhatsApp's 5 MB picture limit goes as a
  picture, everything else as a document that keeps its file name. The
  outbound row keeps a copy of exactly what went out. Nothing is recorded
  when WhatsApp refuses the send.
- **Send a quotation** (`POST …/quotation`): the same PDF Preview / Export
  downloads (`_quote_document`), so it needs the `quotes` view grant, the
  caller's own / team scope and the Role's divisions as well as `whatsapp`
  create. It is sent **only to the person it was made for**: the
  conversation's customer, its lead, or the same phone number
  (`_quote_is_for_conversation`); a quotation for someone else is refused
  (400) rather than sent to the wrong number — link the conversation first.
  `GET …/quotations` lists exactly those. The send is written on the
  quotation's own timeline (`log`, kind `whatsapp`), which counts as activity
  for Follow-ups → Going cold, and on the activity trail (action `share`).
- **Invoices** have no server-built PDF (they print in the browser), so an
  invoice is sent by attaching its saved PDF.
- **The 24-hour rule.** WhatsApp lets a business send a free-form message or
  file only within 24 hours of the customer's last message; after that only
  an approved template message is allowed: the Inbox's **Template** button sends one
  (see "Templates, broadcasts and auto-replies").
  WhatsApp's refusal (error 131047) is shown to staff in plain words
  (`notifications.OUTSIDE_WINDOW_TEXT`).
- **One token.** Files are sent and fetched with the deployment's
  `WHATSAPP_TOKEN` / `WHATSAPP_PHONE_ID`, the same as text replies. A second
  company whose number sits under a different Meta business account would
  need its own token stored per number; that is not built.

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
single-pane layout, the Make lead / Follow-up panels (blank name
refused, lead made once, task saved with its reminder), and files with the
Cloud API faked: a customer's photo shown in the bubble, a PDF opened in the
preview, a voice note played, a PDF attached with a line of text, a
disallowed file type refused, and a quotation sent and reopened.

In the Inbox a message's file shows in its bubble: a picture inline (click
to save), a PDF in the same preview quotations use (`PdfPreviewModal`), a
voice note as "Play voice note", anything else as a named download. The
paperclip beside the reply box attaches a file; the reply text becomes its
caption. "Send quotation" lists this person's quotations with a Send button
each; the sent bubble links back to the quotation.

## Composer and quotation links (works without a WhatsApp Business account)

`backend/wa_compose.py` (pure), the "WhatsApp composer and quotation links" block of `server.py`,
`frontend/src/components/WhatsAppComposer.jsx`, `pages/PublicQuote.jsx`, tests in
`backend/tests/test_whatsapp_composer.py`.

- **The WhatsApp button** on a lead page, a quotation page and a customer page opens the composer instead of a bare
  `wa.me` link. `POST /whatsapp/compose` (`record_type` lead / quote / customer, `record_id`, `origin`) opens the
  record with the caller's own rights and scope (`_timeline_record`; customers: customers view) and returns the
  number (a lead's `whatsapp` first, then `phone` + `phone_country_code`), the ready messages for that kind of record
  already filled in, and for a quotation its link. A record with no number (a quotation saved with a name only) still
  composes: staff type the number. The number is checked the way the server checks phones (`wa_compose.wa_number`:
  +91 = an Indian mobile, other codes 6–14 digits).
- **Ready messages** (`GET|PUT /whatsapp/templates`, settings key `whatsapp_templates`, admin edits them in
  Master Data → WhatsApp messages; an empty list goes back to `wa_compose.DEFAULT_TEMPLATES`). Fields:
  `wa_compose.FIELDS` (`{first_name}`, `{name}`, `{staff}`, `{company}`, `{group}`, `{division}`, `{quote_no}`,
  `{amount}`, `{valid_until}`, `{link}`); an unknown field is refused on save; a sentence whose field is empty is left
  out (`wa_compose.fill`), so a customer never sees `{field}`.
- **Signed with the record's division.** `{company}` is the record's division as the customer knows it: its name in
  Business Settings → Divisions (Madio Doors & Windows, MAP Madio Architectural Plasters, Madio Furniture), else the
  division's quotation preset name, else the company's own name (`wa_compose.brand_name`, `server._wa_brands`;
  "MDW" / "Doors & Windows" read as D&W). A division the company hasn't named, or a record with none, is signed with
  the company's name, never another division's. `{group}` is always the company's own name; `{division}` reads
  "Doors & Windows" for D&W. A customer's messages take the division of their latest quotation, else latest lead,
  else the customer's own (new customers default to Furniture, so it comes last). The same name signs the public
  quotation page, catalogue links (`catalogue_shares.catalogue_division`), payment reminders (the invoice's /
  project's division) and the feedback ask. Saved messages need no change: `{company}` now fills per division.
- **Open WhatsApp** is a plain link (no popup blocker); pressing it also calls `POST /whatsapp/sent`, which writes
  the message on the lead / quotation `log` (kind `whatsapp`: shown as "WhatsApp sent" on the activity timeline and
  counted as follow-up by Going cold), in `notification_logs` (the customer journey, status "Opened in WhatsApp":
  the CRM can't know whether staff then pressed send) and on the activity trail.
- **Sales orders** (added 2026-12-16): the order page (`pages/SalesOrderPage.jsx`) has the same WhatsApp button
  (`record_type` sale, opened through `_timeline_record` → `_sale_or_404`, so the Sales grant, scope and divisions
  apply). An order keeps no number: `server._wa_sale_phone` takes its customer's, else its quotation's, else its
  lead's. Order messages: Order confirmed, Delivery update (`{delivery}` from the challans' delivery status, else the
  lines' fulfilment roll-up, `wa_compose.delivery_text`), Payment reminder, Site visit. The order's `{amount}` is
  its value; the balance and what was paid are never put in a message, because a payment can carry a cash part that
  only view_cash holders see. What was sent goes on the order's `log` and Activity tab. A company's saved message
  list with nothing for orders still offers the order defaults (`wa_compose.templates_for`).
- **What it covers**: `{items}` (`wa_compose.items_text`) names the quotation's current-version lines, or the order's
  lines, by product name and quantity ("Sofa, 4 × Dining chair and 2 more"). It never reads a rate, price, landing
  cost or cash part, so a message can't carry one. The default "Send quotation" message now says "It covers …".
- **WhatsApp Web or the app**: the composer's "Open in" switch (`lib/whatsapp.js` `whatsappHref`,
  `preferredWhatsAppMode`) opens `web.whatsapp.com/send` straight away on a computer, or `wa.me` (the phone app) on a
  phone; the choice is remembered per device. Either way it opens the staff member's own WhatsApp with the text in
  place, and nothing is sent until they press send there.
- **Drafts from other screens**: `WhatsAppComposer` takes `initialText` / `initialLabel`, so a draft written
  elsewhere (an AI follow-up) opens first in the composer as its own chip, logged with `template_id` "draft".
- **Quotation links** (`quote_shares`, token `qt_…`, `/q/<token>`): composing on a quotation makes a link to its
  current version, or reuses the newest one still working for that version (`wa_compose.reusable_share`). It works
  for `SHARE_DAYS` (60) and can be switched off from the quotation's Activity tab ("Links sent to the customer",
  `GET /quotes/{id}/shares`, `POST /quotes/{id}/shares/{share}/stop`). The public page (`GET /public/quotes/{token}`,
  `GET /public/quotes/{token}/pdf`, no login: the token is the credential, the company comes from the share row)
  shows company, number, customer name, total and validity, and the same branded PDF as Preview / Export, for the
  version that was sent. Every open is counted (`views`, `last_viewed_at`); the first, then at most one every
  `VIEW_LOG_GAP_HOURS` (12), is written on the quotation's timeline as "Customer opened the quotation" (kind
  `quote-viewed`, which Going cold does **not** count as follow-up: it is a reason to call them).

## Templates, broadcasts and auto-replies

The AiSensy-style tools, built straight on Meta's Cloud API (no BSP; owner decision 2026-11-24). Pure rules in
`backend/wa_business.py`; routes in server.py's "WhatsApp campaigns" block; screen `pages/WhatsAppCampaigns.jsx`
(`/whatsapp/campaigns`, Sales → WhatsApp Campaigns, on the Inbox's strip; `whatsapp` grant); tests
`tests/test_whatsapp_campaigns.py`.

- **Template messages** (`whatsapp_wa_templates`). Admin: "Read from Meta" (`POST /whatsapp/wa-templates/sync`,
  pages through `/{WABA}/message_templates`; one Meta no longer lists becomes Deleted, a Pending one is kept) and
  "New template" (`POST /whatsapp/wa-templates`, checked by `wab.check_new_template` the way Meta checks: name, kind
  Marketing / Utility, language, numbered `{{n}}` fields not at the start or end, an example per field, heading,
  footer, up to 3 quick replies, one https link button). Both need `WHATSAPP_WABA_ID`. Only `APPROVED` ones are used.
- **Inbox**: Template button (`POST /whatsapp/conversations/{id}/template`, create grant), a reply-window badge
  (`window_open` / `window_closes_at` from `last_inbound_at`, 24 h), STOP badge and "No offers" toggle, tags
  (`tags` on the conversation, `wab.clean_tags`; list filter `?tag=`), and the ad a chat came from.
- **Broadcasts** (`whatsapp_broadcasts` + `whatsapp_broadcast_recipients`). Audience: leads (division, stages, lead
  source, handled by, lead date; the Role's own scope via `_in_scope`), customers, WhatsApp chats (status, tag,
  handled by), pasted numbers, or an earlier broadcast's people who didn't read / reply / whose send failed
  (`wab.retarget`). `POST /whatsapp/broadcasts/audience` counts first (left out: opted out, no usable number,
  repeated). Each template field is filled per person (first name, name, division's company name via `_wa_brands`,
  division, person handling) or a fixed text. Send now or scheduled; at most 5,000 people. The dispatch loop
  (`_maybe_run_wa_broadcasts`, every 15 s) sends 50 at a time, re-checking opt-outs; Meta's delivery reports move each
  person sent → delivered → read (`wab.next_state`, never backwards), a message back within 7 days marks them replied.
  A lead who got one has it on their timeline (`log` kind `whatsapp-broadcast`, not counted as follow-up). Stop
  (`…/cancel`) halts the rest.
- **Opt-out** (`whatsapp_optouts`, one row per number). A customer replying STOP / unsubscribe / opt out is taken off;
  START puts them back (confirmation reply unless switched off). Staff add / remove numbers (Opted out tab, Inbox
  toggle). Opted-out numbers get no broadcast and no Marketing template; replies and Utility templates still go.
- **Auto-replies** (settings `whatsapp_auto_replies`, admin): welcome (first message), keyword (has / is / starts
  with), away (outside business hours, IST); each can also give the chat to a person and tag it; at most once per
  person per wait time (`auto_fired`). Run in the webhook after the message is saved (`_wa_after_inbound`).
- **Click-to-WhatsApp ads**: a message's `referral` is kept; the conversation, its new walk-in and any lead made from
  it carry `ad_source` and the ad's name in remarks.

## Leads from WhatsApp

Salesforce web-to-lead, for WhatsApp (`backend/wa_lead_capture.py`, "WhatsApp → leads" block of `server.py`, Campaigns →
Leads from WhatsApp; settings `whatsapp_lead_capture`, `GET|PUT /whatsapp/lead-capture`, admin saves). Every lead made
this way has source WhatsApp and a `log` entry (kind `whatsapp`) saying how it was made, so it shows on the timeline.
A number that already has an open lead never gets a second one (the chat joins it; a customer's chat is not a new lead).

- **Every new chat becomes a lead** (`new_chats`, off by default): the first message from an unknown number (a new
  walk-in) makes the lead through the same path as Make lead (`_wa_conversation_lead`).
- **Tag a chat** (`tag`, default `lead`, any case): putting the tag on a conversation in the Inbox, or an auto-reply
  rule that tags it, makes the lead once (`_wa_lead_from_tag`; needs the leads create grant, else silently skipped).
- **Staff share a contact card** (`forwarders`: name + number): a staff member chatting on their own phone shares the
  customer's contact card (Share contact) with the business number; each number on the card becomes a lead (or a note
  on their open lead) handed to that staff member, and they get a reply listing what happened (`confirm_to_staff`).
  The staff member's own chat never becomes a lead. Cards from other numbers are just messages.

Forwarding a customer's *message* does not work: WhatsApp drops the original sender's number from a forwarded message,
so the Cloud API only sees the staff member. All of this needs the number on the Cloud API; a number used only in the
WhatsApp Business app must be brought onto the Cloud API first (Meta "coexistence" keeps the app working beside it).
Optional settings: `division` and `assign_to` fill a new lead that has none.

## Team inbox

Salesforce Omni-Channel / Dynamics 365 unified routing, cut to what a small sales team needs (`backend/wa_inbox.py`,
"Team inbox" block of `server.py`, Campaigns → Team inbox; Inbox Mine / Waiting on us / ⚡ saved replies).

- **Who sees which chats** (jags, 2026-12-12: "team should be able to see the chats only tagged to them"): the
  `whatsapp` grant's scope applies to `assigned_to`, like a lead's owner (`_wa_scoped`). Own = chats given to me, team
  = my team's, all (and administrators) = every chat, including ones nobody has yet. A chat outside your scope reads
  as not found everywhere: list, open, reply, files, quotations, tasks, its media, and the broadcast "chats" audience.
  Set each Role's WhatsApp Inbox scope in Role Manager; a grant saved with no scope counts as own.
- **Handing out new chats** (settings `whatsapp_routing`, `GET|PUT /whatsapp/routing`, admin saves; off by default):
  a chat nobody has goes to the owner of the customer's lead (`by_owner`), else to the next person in turn in its
  division's list (`pools`), else (division not known, e.g. a new number) to the next in the `general` list.
  Deactivated staff and shared logins are skipped; `turns` remembers who had the last one per list. Runs after
  auto-replies and lead capture (`_wa_route_new`), so an auto-reply's "give the chat to" and a new lead's owner win.
  Unassigned chats are visible only to all-scope users, so turn this on when Roles are set to own.
- **Waiting on us**: `awaiting_since` is set by a customer's first unanswered message and cleared by a person's reply
  (text, file, quotation or template; not auto-replies, staff-card confirmations or broadcasts). `first_response_at` /
  `first_response_by` keep the first reply. The list returns `waiting_minutes` and `overdue` (past
  `reply_within_minutes`, default 30) and filters `waiting=1`.
- **Saved replies** (settings `whatsapp_quick_replies`, `GET|PUT /whatsapp/quick-replies`, admin saves): title, text
  and an optional division; `GET /whatsapp/conversations/{id}/quick-replies` returns them filled for the chat
  (`{first_name}`, `{name}`, `{company}`, `{staff}`, `{group}`).

## Consent

Dynamics 365 Consent center / Salesforce Contact Point Consent, cut down (`wa_inbox.py` "consent", `server.py`
"consent", Campaigns → Consent). Meta asks that a business has someone's agreement before sending them offers.

- **The record** (`whatsapp_consents`, one row per number: `phone` key, `source`, `note`, `at`, `by`):
  `GET|POST /whatsapp/consents`, `DELETE /whatsapp/consents/{phone}` (whatsapp view / edit). Staff pick how they
  agreed from `CONSENT_SOURCES` (In showroom, Website form, Phone call, Messaged us, Other). A customer's START
  reply adds a row with source "Replied START"; STOP (or adding them to the opted-out list) removes it.
- **Offers only with agreement** (settings `whatsapp_consent`, `PUT /whatsapp/consent-settings`, admin; off by
  default): when on, a Marketing template goes only to numbers with a row, in the Inbox, broadcasts (recipient
  skipped with "No agreement to offers") and follow-ups. Utility templates are never held back. STOP always wins.
  One rule for all three: `_wa_marketing_block` → `wib.marketing_block`.

## Follow-ups

Salesforce Journey Builder / Dynamics 365 customer journeys, built on Flows (docs/FLOWS.md) rather than a second
engine: the step **Send a WhatsApp template** (`whatsapp_template`: `template_id`, `values` with `{placeholders}`
from the record, `skip_if_chatting`, default on). Because it is a Meta-approved template it can go out after a
**Wait N days**, outside the 24 hours. When it runs (`_wa_flow_template`) it skips, with the reason in the flow's
run log, when the record has no phone, the template is gone or not approved, the consent rule above blocks it, the
customer wrote in the last 24 hours (a person should answer them), or a field comes out empty. Sent messages carry
`via_flow` and `by_user` "Flow", so they don't clear the "waiting on us" timer. `GET /flows/meta` lists usable
templates as `wa_templates` for the builder. Campaigns → Follow-ups lists flows that send WhatsApp.

## Chat menus, links and reports

AiSensy-style "interactive" messages, click-to-chat links and reporting (`wa_menu.py`, pure; routes in server.py).

- **Chat menus**: up to 3 reply buttons, or a list of up to 10 choices behind one button (Meta's limits: button
  title 20 characters, list row 24, row detail 72, list button 20, footer 60). An auto-reply can carry one (`menu`
  on the rule, checked by `wab.clean_rules` → `wam.clean_menu`), and so can a reply from the Inbox
  (`POST /whatsapp/conversations/{id}/messages` with `menu`). Like any free-form message it only reaches someone who
  wrote in the last 24 hours. The thread stores the text with the choices shown as `[Sofas] | [Beds]` and the
  menu itself on the message (`menu`). The customer's tap (`interactive.button_reply` / `list_reply`, or a template
  quick-reply `button`) is stored as an inbound message whose `text` is the choice's title, with `choice_id`, so a
  keyword auto-reply set to that word answers it. This gives a simple menu-driven bot; there is no flow designer.
- **Click-to-chat links and QR codes** (setting `whatsapp_chat_links`; `GET /whatsapp/links` for anyone with
  WhatsApp view, `PUT` admin only; Campaigns → Links & QR): each link has a name, a reference (`code`, letters and
  numbers), the WhatsApp number, a first message, a division and a lead source. Its address is
  `https://wa.me/<number>?text=<first message> (Ref CODE)`. When a new chat's message ends with an active link's
  reference, the conversation keeps it in `ad_source` with `source_type` "link" (the same field a click-to-WhatsApp
  ad uses), takes the link's division if it has none, the walk-in gets the remark "From the click-to-chat link:
  …", and the lead made from the chat takes the link's lead source. The screen draws each link's QR code (and a
  print-size PNG) in the browser and gives a copy-paste website button: a fixed green button, plain HTML with no
  outside script, for the website's pages.
- **Reports** (`GET /whatsapp/reports?days=7|30|90`, needs WhatsApp view with the whole company's records;
  Campaigns → Reports): new chats each day, chats answered and not, the typical (median) first reply time overall
  and per person (from `first_response_at` / `first_response_by`), messages in and out (auto-replies, flows and
  CRM sends counted apart), where chats came from (link, ad, post or direct) and how many became leads, and
  broadcast totals with each broadcast's figures.

## What's not built yet

A per-number token for a second company on its own Meta business account, templates with a picture / document
heading, a server-built invoice PDF to send in one click, linking a conversation to a quotation, historical `.txt`
import, the AI-readiness fields, a visual chatbot flow designer (menus plus keyword auto-replies cover simple
menu bots), and showing a
conversation's thread inline on the customer/lead 360 pages. `WhatsAppButton`'s click-to-chat path still never
touches `whatsapp_messages` or a conversation. Ask for the current plan rather than assuming any of it exists.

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
| `WHATSAPP_WABA_ID` | templates | the WhatsApp Business Account ID; reading and adding templates from the CRM |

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
  `media_mime_type`/`media_caption`/`media_file_name`, `media_file_url`
  (where the copy is kept: server-side only), `media_content_type` (what the
  bytes were checked to be), `media_size`, `ref_type`/`ref_id` (a sent
  quotation), `wa_message_id`,
  `status` (`received`/`sent`/`delivered`/`read`/`failed`), `created_at`,
  `by_user` (outbound only), `menu` (a sent chat menu), `choice_id` (a customer's tap on one).
- `whatsapp_numbers`: `id`, `tenant_id`, `phone_number_id`, `display_phone`,
  `label`, `created_at`.
- `whatsapp_conversations`: `id`, `tenant_id`, `phone` (the thread's own
  identity — never touched by relations.py's "live copy" propagation),
  `contact_name`, `status` (open/pending/resolved), `assigned_to`,
  `division`, `customer_id`/`lead_id`/`project_id`/`visitor_id`,
  `unread_count`, `last_message_at`, `last_message_text`, `created_at`; team inbox: `assigned_at`, `assigned_by`
  ("Routing" when handed out), `awaiting_since`, `first_response_at`, `first_response_by`.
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
