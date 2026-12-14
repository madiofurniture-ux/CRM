# Why the CRM feels slow, and what to do (2026-11-12)

Measured on the live Render service and on the app itself (`backend/tests` can count database reads per request; the
script used is described at the end).

## What was found

1. **The API runs on Render's free plan** (`madio-crm-api`, plan `free`). It gets **0.15 of a CPU and 512 MB**, and it
   **goes to sleep after 15 minutes without a request**; the first person to open the CRM after a quiet spell waits
   for it to start again (typically 30 to 60 seconds). Render's metrics show six different server instances in the last
   14 hours, which is that sleeping and waking (plus our own deploys). Memory use is 160 to 340 MB of 512, CPU is low on
   average but the 0.15 limit makes every busy moment slow.
2. **The API is in Oregon (US West); the staff are in Hyderabad.** Every click is one or more requests across the world
   (very roughly a quarter of a second each way before any work is done). A screen that makes several calls in a row
   multiplies it. **Where the MongoDB Atlas cluster is, was not visible from here** (Atlas access is switched off for
   the assistant). If it is in a different region from the API, every database read inside a request pays the same
   delay again, which is the single biggest multiplier.
3. **Each request read the database four times, one after another**: the signed-in person, the company's hide rules, the
   company's Roles, then the data. The Daily Planner (`/api/my-day`) made 22 reads in a row.

## What changed in the code (this release)

- `backend/tenant_cache.py`: a company's **Roles** and **hide rules** are remembered for 10 seconds
  (`TENANT_CACHE_SECONDS`, `0` switches it off) and forgotten the moment this server changes them, so a Role edit shows
  at once. A list screen now makes **2 reads instead of 4**. The person's own record is never remembered: deactivating
  someone, a changed password or "sign out everywhere" still end access on the next request.
- `/api/my-day` asks for its six independent reads together (22 → about 20 reads, but the wait is now the longest one,
  not the sum).

## What only the owner can do (biggest first)

1. **Move off the free plan.** Render dashboard → madio-crm-api → Settings → Instance type. *Starter* (about US$7 a
   month) is always on, so no more waking-up waits. *Standard* (about US$25 a month, 1 CPU and 2 GB) is what to choose
   if it is still slow for several people at once. Check the current prices on Render's pricing page.
   - **Free stopgap until then:** a monitor (for example UptimeRobot, free) that opens
     `https://madio-crm-api.onrender.com/api/` every 5 minutes keeps it awake during working hours. It does not
     remove the 0.15 CPU limit.
2. **Put the API and the database in the same region, near Hyderabad.** In Atlas: the cluster's *Cloud provider and
   region*. Render's nearest region is **Singapore**; Atlas offers AWS Singapore (ap-southeast-1) and Mumbai
   (ap-south-1). Best is API and database both in Singapore (or database in Mumbai with the API in Singapore).
   A Render service's region can't be changed, so this means creating a new service in Singapore, pointing it at
   the same repository and environment variables, then switching the Cloudflare API address (`BACKEND_URL` /
   `functions/api`) to it; the old one stays as the rollback. Moving an Atlas cluster to another region is an Atlas
   setting (live migration). Do both in a quiet window and tell me before you start.
3. **Check Atlas's size.** A free (M0) or shared tier is slow for sorting and counting on larger lists; the Performance
   Advisor in Atlas lists missing indexes (the app creates the main ones at start-up).

## How to see the effect
After the plan change, open the CRM after 30 minutes of nobody using it: the first page should load in a few seconds,
not a minute. In Render → madio-crm-api → Metrics, HTTP latency and instance count show the improvement.

## The measuring script
It runs the real FastAPI app on an in-memory database with every collection call counted, signs in as an administrator
and opens the common screens twice (the second visit is what a person sees after the first). Reads per screen after this
release: lists 2, Alerts 5, Lead follow-ups 4, Daily Planner about 20 (in parallel).


# Second look (2026-11-16)

Live metrics for `madio-crm-api` (Render, plan **free**, region **Oregon**) for the 42 hours to 16 Nov:

- **About 17 different server instances in 42 hours**: the server went to sleep and woke again roughly every 2 to 3 hours,
  and every wake is a cold start (up to a minute) for whoever opens the CRM first.
- **CPU is not the problem on average** (about 0.004 of the 0.15 CPU in use). It is the **cold starts and the distance**.
- **Memory touched 510 MB of the 512 MB limit** on 14 Nov (07:00), otherwise 160 to 250 MB. A server at its memory limit
  is restarted by Render, which looks like another sleep. The likeliest cause is the Stock list (below).
- Render's HTTP latency and request logs are empty on the free plan, so per-request times can't be read there.

What a screen costs, measured on the app (calls made when a page is opened; every call is a trip to Oregon):

| Screen | Before | After this release |
|---|---|---|
| Leads | 33 | 19 |
| Quotations | 28 | 14 |
| Others | 12 to 17 | unchanged |

## What changed in the code

1. **Identical requests made at the same moment are sent once** (`frontend/src/lib/api.js`). The cache only filled when an
   answer arrived, so a screen whose parts all asked for the same thing together sent every request (Leads asked for
   `/notifications/templates` 15 times, one per row; Quotations 14 extra). Now a read already on its way is shared, each
   caller keeps its own copy of the data, a failure reaches everyone waiting and is not kept, and an answer that was
   already on its way when something was saved is not cached as fresh.
2. **The Stock list no longer reads every item's full-size pictures** (`INVENTORY_LEAN_STAGES` in `server.py`,
   `make_crud(lean_list=)`). It used to read up to 8 pictures of about 100 KB per item out of the database and hold them in
   memory, then discard them and send a small thumbnail. The database now drops them first and works out the picture
   count and flag itself (same result as `redact_inventory`, tested row for row). If the database ever refuses that
   read the list falls back to the old one. The stock analytics, data-health report and Tally stock refresh skip pictures
   too (`NO_PICTURES`).
3. **The sign-in screen wakes the server** while the person types (`pages/Login.jsx`), so the sign-in itself is not the one
   that waits.

## Still the biggest wins, and only the owner can do them
1. **Render plan: Starter or higher** (always on, no cold starts, no 15-minute sleep). Free stopgap: UptimeRobot (free)
   opening `https://madio-crm-api.onrender.com/api/` every 5 minutes during working hours.
2. **API and database in the same region, near Hyderabad** (Render Singapore; Atlas AWS Singapore or Mumbai). Where the
   Atlas cluster is was not visible from here. If it is not next to the API, every database read inside a request pays the
   distance again.
3. **Every full page load makes about 12 shell calls** (profile, tenant, Roles, attendance, guide, linked accounts,
   presence, reminders, custom fields…), each a trip to Oregon. Combining them into one call, or running the ones the screen
   does not need until it has drawn, is the next code step.


# Indexes (2026-11-17)

The app opens, saves and links every record by its `id` inside its company, and sends every list sorted by date and
document number, but the database had an index for almost none of that: each such read went through the whole
collection, and each list was sorted from scratch on every open. It does not show with a few hundred records and gets
steadily slower as the data grows.

`server.ensure_indexes` (plan in `server.index_plan`, tests in `tests/test_startup_indexes.py`) now makes, at start-up
and in the background:

- `tenant_id, id` on every company-data collection (`tenancy.TENANT_COLLECTIONS`). The same index answers the start-up
  check for rows with no company (`backfill_tenant`) without reading every row.
- `tenant_id` + the list's own order (`lifecycle.list_order`) on every collection with a list, so a new entry in
  `LIST_ORDER` gets its index by itself.
- `quote_lines` by quotation; `users` and `sessions` by `id` (read on every request), `sessions` by person.

None is unique, each is made on its own (one the database refuses is logged, the rest go on), and on a database that
has them already the step is a quick check. The first start after this release builds them; on a small or shared Atlas
tier that can take a minute or two in the background.

Not done here: an index for the financial-year start-up check (`backfill_fy`), paging on the lists, and moving
pictures out of the database.

# One page-load call (2026-11-17)

Every full page load asked for six things one after another, and the menu had to wait for two trips in a row
(`/auth/me`, then the company and Roles). `GET /api/bootstrap` now answers all six in one trip: `user` (= `/auth/me`),
`tenant` (`/tenants/me`), `roles` (`/roles`), `business_profile` (`/settings/business-profile`), `guide` (`/me/guide`)
and `linked_accounts` (`/auth/linked-accounts`). Each part is the very function its own route runs, read together
(`asyncio.gather`); the six routes are unchanged. An account that still has to choose its password gets `user` only.

In the app, `lib/bootstrap.js` makes the call once per sign-in and shares it: `AuthContext` (profile, company, Roles),
`TenantConfigContext` (divisions; a reload after a save always asks afresh), `GuideProvider` and `OrgSwitcher`. Each keeps
its own call as the fallback when the combined answer is not to be had (an older server), so frontend and backend can
deploy in either order. Measured on the local app: the dashboard went from 15 calls to 10, Leads from 19 to 14.
Tests: `tests/test_bootstrap.py` (each part equals its route, no other company's data, password-setup accounts),
`AuthContext.test.jsx`.

Still separate, on their own timers: presence, reminders, attendance, picklists.


# Memory (2026-11-18)

Render e-mailed that `madio-crm-api` exceeded its memory limit. Its events show the 512 MB free-plan server killed
and restarted four times on 18 Nov (06:04, 06:33, 08:45, 10:58 UTC, i.e. 11:34 am to 4:28 pm IST); each instance
climbed through the working day (173 → 470 MB on 17 Nov) and never came back down. The requests just before a
kill were the team adding and deleting stock pictures.

Cause: every uploaded picture was decoded at full size before being shrunk to 1000 px. A 12-megapixel phone photo
took about 140 MB at its peak, and glibc kept the freed memory instead of returning it, so a few uploads in a row
filled the server.

Fixed in code:

- `pictures._open(raw, target)`: a JPEG is decoded at a reduced scale (`Image.draft`, never below twice the stored
  size) and anything larger is shrunk to twice the stored size before border trim, contrast and sharpening. A phone
  photo now peaks at ~38 MB (was ~141 MB); the stored picture is the same 1000 px.
- `server._prepare_picture`: pictures are prepared one at a time across the server (`_PICTURE_TURN`), and the freed
  memory is handed back after each (`malloc_trim`).
- At start-up: fewer malloc arenas (`mallopt M_ARENA_MAX = 2`) and a one-minute `malloc_trim` (`_memory_housekeeping`).
- Measured in-process, 8 phone photos in a row: before, 139 → 196 MB and it stayed; after, it never rose and ended at
  108 MB.

Still the owner's call: the free plan's 512 MB leaves little room. Render's Starter plan (also 512 MB) removes the
idle sleep; Standard (2 GB) removes this ceiling. PNG pictures (rare; no reduced decoding) still peak at ~95 MB.


# Memory, again (3 Dec)

Render's own events for `madio-crm-api` (now the paid Starter plan: 0.5 CPU, 512 MB, Oregon) show the server **killed
for running out of memory three times in two days**: 2 Dec 12:25 UTC, 3 Dec 07:13 and 14:55 UTC (5:55 pm, 12:43 pm and
8:25 pm IST). Each restart is about 25 seconds with no server: those are the 109 "502" errors in Render's metrics for
2–3 Dec, and every screen open at that moment fails or hangs. Each time, the requests just before were the Stock
screens: the Stock list, an item's history, its pictures and an edit, the stock movements summary.

The cause was pictures read where nothing shows them. A stock item holds up to 8 pictures (~100 KB each), and:

1. **Every edit wrote the whole item, pictures and all, into the activity trail twice** (`before` and `after`). Opening
   an item's history (`GET /activities?entity=inventory`) read every one of those back, and the Audit Trail read up
   to 2,000 such rows at once. Now `record_activity` keeps pictures out (`_slim_for_log`: `images` becomes
   `picture_count`, a stored picture "(picture)", a web link is kept), and the trail is read without them
   (`ACTIVITY_LEAN`, also the customer / project timeline), so rows logged before this change are light too.
2. **The stock movements summary read every item's full record** to show its name. It now reads only `sku` and
   `name` (and the movements only `product_id`, `type`, `qty`).
3. **The product lookup** (Store Walk, quotation lines; up to 60 items a page) and **global search** read each item's
   pictures and threw them away. They no longer read them.

Also in this release:

- **Fewer permission checks by the browser.** The website calls the API at another address, so before a call the
  browser first asks the API whether it may (an extra `OPTIONS` trip to Oregon; they are a good share of the request
  log). The answer is now remembered for a day (browsers keep it at most 2 hours) instead of 10 minutes.
- **The menu stays on screen while a page loads for the first time.** The page's code downloads inside the page area
  (`Layout.jsx`) instead of the whole window turning into the loader.

What only the owner can do, still in order:

1. **API and database near Hyderabad** (Render Singapore + Atlas Mumbai / Singapore): every call now crosses to
   Oregon and back, and every database read inside it too if Atlas is elsewhere. Atlas's region can't be seen from
   here (Atlas has AI access switched off for the organisation).
2. **Calls through the website's own address.** If the Cloudflare Pages project for crm.madio.in has
   `REACT_APP_BACKEND_URL` set, removing it sends every call through `/api` (the `functions/api` forwarder), and the
   browser's `OPTIONS` permission trips go away entirely. Try it on staging first.
3. The Vercel project "madio" is an older Vite build on vercel.app addresses only; it does not serve crm.madio.in, so
   the paid Vercel plan doesn't change the CRM's speed.


# Lists that stop short (2026-12-14)

Every list is read whole and filtered in the browser, so each list read stops at a fixed number of rows: 3,000 for the
lists made by `make_crud` (Leads, Quotations, Walk-ins, Customers, Tasks, Stock and the other 23), and 3,000 or 5,000
for about 100 lists with their own routes. Until now a list that reached its limit simply ended, and nobody could tell
the rest were missing.

**The guard** (`backend/list_cap.py`, MADIO CRM build plan session 1):

- A `make_crud` list reads one row more than its limit (`server.LIST_LIMIT`, 3,000). When that row is there, the answer
  is cut back to 3,000 and carries `X-List-Truncated: true` and `X-List-Limit: 3000`. The body is still the same JSON
  list, so every screen, picker and export that reads it is unchanged. The server logs a warning naming the list.
- The headers are exposed to the website through CORS (`expose_headers`), since a cross-origin answer hides them
  otherwise.
- `frontend/src/lib/api.js` hands every GET answer, fresh or from its cache, to `lib/listCap.js`, which keeps which
  lists were cut on the screen the person is on. `components/ListCapBanner.jsx`, mounted once in `Layout.jsx` above every
  page, then says "Showing the first 3,000 leads in this list's order. The rest aren't loaded here, so this page's search
  and filters won't find them." It says "first" in list order (lifecycle.LIST_ORDER), not "newest", because some lists
  sort by name or code. A full answer for the same address clears it; notes from screens the person has left are dropped.
- New Leads indexes for the list's own filters (`EXTRA_INDEXES`): owner + date (own / team scope), division + date
  (the divisions a Role sees) and stage. Server-side paging for Leads (build plan session 4) reuses them.

**Compared with Salesforce and Dynamics 365.** Both load a page at a time from the server and show the total, and
neither cuts a list without saying so: Dynamics shows "5000+" on a very large count, Salesforce list views page through
every record. This guard is the "never silent" half; paging Leads on the server (session 4) is the other half, after
which the Leads list no longer stops at 3,000 at all.

**Not covered yet.** The ~100 lists with their own routes (not `make_crud`) still stop at their limits without the
headers; they are added to the guard as each is moved to paging, or one by one where a list is found to be near its
limit. Use `list_cap.read(cursor, limit, response, "name")` in such a route.
