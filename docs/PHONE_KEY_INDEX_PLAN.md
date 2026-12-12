# Phone key index plan

Status: plan, not built yet (2026-12-12). It follows on from `docs/PHONE_NUMBERS.md` "Searching as you type".

## Why

Every lookup by number matches the digits however the number was stored. `lc.phone_regex` / `lc.phone_search_regex` put `\D*` between the digits, so "+91 98851 62668", "098851-62668" and "9885162668" are all found. A pattern like that can't use an index. MongoDB reads every record of the company in that collection and runs the pattern on each one, and it does that on every keystroke search, in every collection.

PR #106 cut the number of reads per search (81 → 5 for a partial number). Each of those reads is still a scan of the whole collection, so search gets slower as the data grows. Contacts already solved this: every contact card stores `phone_key`, the last ten digits (`contacts.norm_phone`). This plan gives every collection people search by number the same field and an index on it.

## The field

| Field | Value | Example |
|---|---|---|
| `phone_key` | `lc.phone_key(phone)`: digits only, last ten when there are ten or more; `""` when there is no number | "+91 98851 62668" → `9885162668`; "+971 501234567" (`phone` = `501234567`) → `501234567` |
| `alt_phone_key` (customers only) | the same, for `alt_phone` | |

- It is always derived from `phone`, never typed. The national `phone` and `phone_country_code` stay the record of truth (`docs/PHONE_NUMBERS.md`).
- Numbers shorter than ten digits (some Gulf numbers) keep all their digits, as `lc.phone_key` already does. Two such numbers from different countries could share a key. That is acceptable, because matching already ignores the country code.
- A field holding two numbers ("98490 12345 / 98480 54321", only in older rows) gets the key of its last ten digits. Data check → Phone numbers already lists these for a person to split.
- `contacts.phone_key` already exists and keeps its meaning. `contacts.norm_phone` gives `""` for fewer than ten digits, which differs from `lc.phone_key`. Contacts keep their own rule so that duplicate matching doesn't change.

## Which collections

Tier 1 covers the search boxes and identity matching, where most of the time goes. Do these first.

| Collection | Phone fields | Who looks it up by number |
|---|---|---|
| `customers` | `phone`, `alt_phone` | `/customers/search`, `/customers/duplicates`, `relations.customer_by_phone`, `_raise_duplicate`, order-paid upsert, `/search` |
| `contacts` | `phone` (has `phone_key`; index it) | `/customers/search` (via), `/contacts`, contact dedupe |
| `leads` | `phone` | `/customers/search`, `/leads/phone-lookup`, `_open_leads_by_phone`, `_lead_by_phone`, `_leads_for_quote`, `/search` |
| `visitors` | `phone` | `/customers/search`, Log Visitor phone-owner check, `_link_call`, `/calls/lookup` |
| `quotes` | `phone` | `/customers/search`, `_customer_match`, `_quote_trace`, `/calls/lookup`, `/search` |
| `architects` | `phone` | `/leads/reference-options`, change-to-architect, `/search` |

Tier 2 is looked up by number less often, from record screens rather than search boxes. Do these after Tier 1 proves out.

| Collection | Phone fields | Who looks it up by number |
|---|---|---|
| `projects` | `phone` | `/projects/search`, `/calls/lookup` |
| `dw_surveys` | `phone` | `/calls/lookup` |
| `calls` | `phone` | `/calls/lookup` history |
| `service_tickets` | `phone` | Service list search |
| `invoices`, `payments`, `sales` | `phone` | `/journey/{phone}`, the activity timeline (`_timeline_matches`) |

These are not indexed, either because they are small or are never searched by number. Do not add the field to them:

- `users`, `vendors`;
- stakeholder people embedded inside projects;
- `driver_phone`, `contact_phone` and `recipient_phone`.

`whatsapp_*` already stores a clean number with its own index.

## The index

One index per Tier 1 / Tier 2 collection, added to the start-up `asyncio.gather` of non-unique lookups (the block with `leads (tenant_id, phone)`):

```python
db.<coll>.create_index([("tenant_id", 1), ("phone_key", 1)], name="tenant_phone_key")
db.customers.create_index([("tenant_id", 1), ("alt_phone_key", 1)], name="tenant_alt_phone_key")
```

- **Not partial.** MongoDB only uses a partial index when the query itself implies the filter. `{"phone_key": {"$regex": "^9885"}}` doesn't imply `$gt: ""`, so a partial index would be skipped for exactly the searches this plan is for. Blank keys cost a few bytes each.
- **Not unique (yet).** Families share numbers, and stored duplicates exist. Uniqueness is the last phase, below.
- The existing `customers (tenant_id, phone)` unique index and `leads (tenant_id, phone)` stay until that phase.
- Size: about 30 bytes per record per index, roughly 3 MB per 100,000 records.

## How lookups use it

One helper in `lifecycle.py` replaces the `\D*` patterns wherever the key exists:

```python
def phone_key_clause(typed, *, whole: bool, field: str = "phone_key") -> dict:
    """{field: …} for a number typed anywhere, or {} below four digits."""
```

| What was typed | Clause | What the index does |
|---|---|---|
| A full number (whole=True: duplicates, links, `/leads/phone-lookup`) | `{"phone_key": "9885162668"}` | exact seek, reads only the matches |
| A partial number, from the start ("9885", "+91 98851") | `{"phone_key": {"$regex": "^98851"}}` | range seek on the index, reads only the matches |
| A partial number, from the middle ("162668") | `{"phone_key": {"$regex": "162668"}}` | scans the index keys only (small, in memory), then reads only the matches, not every record |

`lc.search_digits` already strips "+91" / "0091" / a leading 0, so the digits always line up with the key.

Through the change-over, every clause is `{"$or": [<key clause>, {"phone_key": {"$in": [None, ""]}, "phone": {"$regex": <old pattern>}}]}`. A record not yet given its key is still found the old way. Once Data check shows no record missing its key, the fallback is removed (a setting `phone_key_reads: "only"`), and the old patterns stay only in `phone_cleanup`.

Places to change:

- `_person_search_clauses` and `_PERSON_SOURCES` (`/customers/search`), and `_count_per_customer`;
- `customer_duplicates`, `relations.customer_by_phone`, `_raise_duplicate`;
- `_open_leads_by_phone`, `_lead_by_phone`, `lead_phone_lookup`, `_leads_for_quote`, `_customer_match`, `_quote_trace`;
- `_link_call` and `calls_lookup`, `project_search`, `lead_reference_options`, `list_contacts`;
- the header `/search`, `shortlist_clients`, `_timeline_matches` and `journey`.

## Keeping the key right on every write

A stale key is worse than none, because the record silently stops being found. So:

1. **One function** `lc.phone_keys_for(coll, fields) -> dict` returns `{"phone_key": …}` (plus `alt_phone_key` for customers) when `fields` holds `phone` / `alt_phone`, and `{}` otherwise. `PHONE_KEY_FIELDS = {"customers": ("phone", "alt_phone"), "leads": ("phone",), …}` lists the collections and fields.
2. **Inserts** go through `tenancy.stamp`, so `stamp` calls it for collections in `PHONE_KEY_FIELDS`. Every insert is covered without touching each route.
3. **Updates:** `make_crud`'s update path, and every hand-written `$set` that carries `phone`, merge `lc.phone_keys_for(coll, set_doc)` into the `$set`. That covers:
   - customer / lead / walk-in / architect edits;
   - the contact edits that already do this;
   - `phone_numbers_apply` and `phone_numbers_undo`, which today set the key only for contacts;
   - contact dedupe, merges, imports (Tally, spreadsheets) and the order-paid upsert.
4. **A guard test** (`tests/test_phone_key_writes.py`) does two things. It creates and edits one record per `PHONE_KEY_FIELDS` collection through the API and asserts the stored `phone_key`. It also reads `server.py` and fails on any `update_one` / `update_many` / `find_one_and_update` whose `$set` names `"phone"` without `phone_keys_for` nearby. It reads the source the way `tests/test_module_registry.py` does.
5. **Drift check:** Admin → Data check → Phone numbers gains a row per collection: "N records whose phone key doesn't match their number". "Fix" recomputes the key (writes only `phone_key`, recorded in `phone_fix_runs` like a number fix, undoable).

## Filling in older records

- An admin run, Data check → Phone numbers → "Add phone keys" (`POST /admin/phone-keys`), plus a run once at start-up when any Tier 1 collection has records without the field.
- In batches of 1,000 per collection: find records missing the key or whose key doesn't match, compute it in Python with `lc.phone_key`, then `bulk_write` of `UpdateOne({"id": …, "phone": <as read>}, {"$set": {"phone_key": …}})`. The `phone` in the filter means a number edited mid-run is left for its own save to key.
- It is idempotent and safe to run twice. It only adds a derived field, so undo is `$unset` and no `before` list is kept.
- Scoped per company (`tenancy.scope`), never an unscoped `find({})`.

## Rollout order

| Step | Ships | Risk | Undo |
|---|---|---|---|
| 1 | `phone_keys_for` on every write, plus the guard test | none: a new field nobody reads | leave it |
| 2 | backfill run plus drift row | write load once, in batches | `$unset phone_key` |
| 3 | indexes at start-up | built in the background on Atlas | drop the index |
| 4 | lookups use `phone_key_clause` with the old-pattern fallback | answers must not change | setting `phone_key_reads: "off"` |
| 5 | drift is 0 for a week: remove the fallback | a missed write path hides a record | setting back to `"fallback"` |
| 6 (later) | customers unique on `(tenant_id, phone_key)` after duplicates are merged; drop the raw `phone` unique index, which misses "+91 98851…" vs "98851…" today | refused saves if duplicates remain | drop the index |

Steps 1–3 can ship together. Step 4 is its own PR.

## How we'll know it worked

- The 2,000-customer harness (`/tmp/perf/search_loop.py` style) and `tests/test_customer_search_speed.py` keep their read counts. The differential check (old vs new answers on the same data) stays byte-identical for full, partial-start, partial-middle and name searches.
- On Atlas, `explain("executionStats")` for `/customers/search?q=9885` on each Tier 1 collection shows `IXSCAN` on `tenant_phone_key`, with `totalDocsExamined` close to `nReturned`. Before, it showed `COLLSCAN` with docs examined equal to the company's whole collection.
- The Atlas profiler or slow-query log has no `phone` regex scans from search endpoints after step 5.

## Not in this plan

- Searching by the last few digits only ("…6977") already works through the middle-digits case (index-key scan). A reversed key for a true suffix seek is only worth adding if the profiler shows it is common.
- The other number fields (`driver_phone` and the rest) and people embedded in projects.
- Name search speed. Name prefixes already have `customers (tenant_id, name)`; the "any word" pattern is a separate question.

## Claude Code prompt (step 1–3)

> In the MADIO CRM repo, follow `docs/PHONE_KEY_INDEX_PLAN.md` steps 1–3 (do not change any lookup yet).
> Follow CLAUDE.md: every doc carries `tenant_id` and `division`, queries go through `tenancy.scope`, writes go through `tenancy.stamp`, and there is no unscoped `find({})`.
> 1. In `backend/lifecycle.py` add `PHONE_KEY_FIELDS` (Tier 1 and Tier 2 collections from the plan) and `phone_keys_for(coll, fields)`, using `phone_key()`.
> 2. Call it from `tenancy.stamp` for inserts. Merge it into the `$set` of every update that writes `phone` or `alt_phone`, including `make_crud` updates, `phone_numbers_apply` / `phone_numbers_undo`, contact dedupe and merges, imports, and the order-paid customer upsert.
> 3. Add `tests/test_phone_key_writes.py`. It creates and edits one record per collection through the API and asserts `phone_key`. It also fails on a `$set` of `"phone"` without `phone_keys_for`.
> 4. Add `POST /admin/phone-keys` (admin only, per company, batches of 1,000, `bulk_write`, filter on the `phone` as read, idempotent). Add a start-up run when Tier 1 records lack the field, and a drift row with Fix on Data check → Phone numbers.
> 5. Add the non-partial `(tenant_id, phone_key)` indexes (and `customers (tenant_id, alt_phone_key)`) to the start-up non-unique index block.
> 6. Run `cd backend && python -m pytest tests -q` and `cd frontend && CI=true npm test -- --watchAll=false`. Update `docs/PHONE_NUMBERS.md` "Searching as you type" to point here.
