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
