# Performance (2026-10-21)

## What makes the CRM slow, measured
Production API (`madio-crm-api`, Render):
- **Free plan.** 0.15 of one CPU and 512 MB, and the service **sleeps after ~15 idle minutes**. On 20 Oct it
  started 10+ times between 08:50 and 16:00 IST; whoever opened the CRM next waited for it to wake.
- **Far from its database.** Startup made ~145 database calls in ~33 s: about **225 ms per call**. The service runs
  in Oregon (US); the MongoDB Atlas cluster is evidently in Asia. Every screen pays this per call (4–6 calls for a
  list = ~1 s of waiting before any work).
- People are in Hyderabad, so the browser → Oregon leg adds ~250 ms to every request as well.

## Fixed in code
| | Before | After (simulated 225 ms per database call) |
|---|---|---|
| Server start (`startup`) | 212 s (979 calls one after another) | 3.9 s |
| First picture-gallery page (thumbnails made one by one, 2 calls each) | ~13 s on production for 30 items | 1.2 s |
| Lists (quotes, visitors…: settings and Role read together) | 0.91 s | 0.68 s |
- `backfill_tenant`, `backfill_fy` (one write per financial year), the role-login seeding and the index creation run
  side by side instead of one call at a time.
- `_fill_thumbs`: the missing pictures in one read, the thumbnails written together; `_warm_thumbnails` makes the
  rest in the background after a start (40 at a time, pausing between batches), so nobody waits for them.
- `make_crud` lists read the company's hide rules and the caller's Role at the same time.
- Measured with a harness that delays every database call by the production round trip (`latency.py` in the
  session notes); the website itself is small (main script 143 KB compressed, screens load on demand) and API
  responses are already gzip-compressed.

## What only the Render / Atlas settings can fix (owner decisions)
1. **Starter plan for `madio-crm-api`** (Render → service → Settings → Instance type): no sleeping, ~3× the CPU.
   The single biggest change for staff: no 30–60 s wake-ups.
2. **Server next to the database, near India.** Check the Atlas cluster's region (Atlas → Database → cluster). Render
   cannot move a service between regions; a new service in **Singapore** (same repo, `main`, same environment
   variables) then pointing the Cloudflare `BACKEND_URL` / Pages project at it, and retiring the Oregon one. With
   Atlas in Mumbai or Singapore that turns ~225 ms per database call into ~5–35 ms and the browser leg into ~60 ms.
