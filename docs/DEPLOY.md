# Deploying the CRM

Three ways to run it, from simplest to most scalable. All three run the same
code; a business is configuration (`.env` + Admin → Business Setup), never a
fork.

| | Who it suits | Monthly cost (approx.) | Effort |
|---|---|---|---|
| **A. One server, Docker** | A single business, an on-premise office PC, or a reseller hosting a few customers | ₹400–1,500 VPS, or ₹0 on an office machine | 10 minutes |
| **B. Managed cloud** (Render + MongoDB Atlas + Cloudflare Pages/Netlify) | The SaaS: many companies on one shared deployment | free tiers to start; ~US$7–60 as usage grows | 30 minutes |
| **C. Any container platform** (Cloud Run, Fly.io, Railway, ECS) | Teams already on one | varies | the images from A |

---

## A. One server with Docker (recommended for a first customer)

Needs: a Linux machine (2 GB RAM is enough) with Docker and Docker Compose v2.

```bash
git clone <this repo> crm && cd crm
./deploy/install.sh "Sunrise Interiors"                          # office network, http://<server>:8080
DOMAIN=crm.sunrise.in ./deploy/install.sh "Sunrise Interiors"    # public, https://crm.sunrise.in
```

For a public domain, first point its DNS **A record** at the server and open
ports **80 and 443**. The certificate is fetched and renewed automatically.

The installer:

1. writes `.env` (mode 600) from `.env.example`:
   - a random `JWT_SECRET` and a random 6-digit admin PIN;
   - your company id and name;
   - `SEED_MODE=clean` (one admin, no sample data);
   - with `DOMAIN`, the `https` profile;
2. runs `docker compose up -d --build`, which starts:
   - **mongo**: data on the `mongo-data` volume, never published to the host;
   - **api**: FastAPI, running as a non-root user, with uploads on the `uploads` volume;
   - **web**: nginx serving the app, with `/api` proxied and security headers set;
   - with `DOMAIN`, **https**: Caddy with automatic Let's Encrypt certificates and HSTS;
3. waits for `GET /api/health` and prints the address and the first login.

Then sign in ("Sign in with your username" → `admin` + the PIN) and open
**Admin → Business Setup** to enter the GSTIN and address, the industry and the modules.

| Task | Command |
|---|---|
| Health and go-live check | `./deploy/doctor.sh` |
| Back up (database + uploads, keeps 14) | `./deploy/backup.sh` |
| Nightly backup (cron) | `30 2 * * * cd /opt/crm && ./deploy/backup.sh >> backups/backup.log 2>&1` |
| Test a backup | `./deploy/restore.sh backups/db-….tar.gz restore_check` (a new database; live data untouched) |
| Restore the live database | `./deploy/restore.sh backups/db-….tar.gz crm --replace` (asks you to type the name) |
| Restore uploaded files | `./deploy/restore.sh backups/uploads-….tar.gz` |
| Upgrade | `./deploy/update.sh` (backs up, pulls, rebuilds, checks) |
| Logs | `docker compose logs -f api` (each container keeps 50 MB of logs at most) |

`backups/` holds every customer record. It is git-ignored and private (700/600).
Copy it to another machine or a cloud drive as well: a backup on the same disk
won't survive a disk failure.

**Settings** live in `.env`, and every one is documented in `.env.example`.
Branding (`PRODUCT_NAME`, `LOGO_LETTER`, `HERO_*`) is baked into the web image,
so after changing it run `docker compose up -d --build web`.

**No public IP** (an office PC): leave `DOMAIN` empty and use a Cloudflare
Tunnel to `http://localhost:8080`.

**Safety built in:**
- The API refuses to start without a strong `JWT_SECRET` (`REQUIRE_JWT_SECRET=1` in compose).
- nginx trusts `X-Forwarded-For` only from the bundled HTTPS proxy, so a forged header can't get round the sign-in lockout.
- The API runs one worker on purpose: quote-to-order locks are in-process. Scale with a bigger machine, not more workers.

---

## B. Managed cloud (the multi-company SaaS)

This is how the original install runs today.

- **API** — Render, from `render.yaml` (Blueprint). Set `MONGO_URL`,
  `CORS_ORIGINS`, and for a SaaS deployment `SEED_MODE=clean`,
  `DEFAULT_TENANT`, `DEFAULT_TENANT_NAME`, `OWNER_ADMIN_PIN`,
  `LOGIN_PROFILE_TILES=false`. The free plan sleeps when idle
  (`.github/workflows/keep-backend-alive.yml` pings it); use a paid plan for
  paying customers.
- **Database** — MongoDB Atlas (M0 free to start, M10+ for production with
  backups).
- **Web** — Cloudflare Pages or Netlify from `frontend/` (`npm run build`,
  publish `build/`). Proxy `/api/*` to the API (see `netlify.toml`;
  **change its target URL** to your own API before deploying — it points at
  the original install) or set `REACT_APP_BACKEND_URL` and `CORS_ORIGINS`.
- **Files** — `STORAGE_BACKEND=sharepoint` (docs/SHAREPOINT.md) or `s3`;
  Render's disk is wiped on every deploy, so local uploads are refused there.

Onboard each customer from **Platform → Customers** (owner company only):
company, industry pack, plan, first admin. See `docs/BUSINESS_SETUP.md`.

---

## C. Other container platforms

`backend/Dockerfile` (listens on `$PORT`) and `frontend/Dockerfile` (nginx on
80, proxies `/api` to a host named `api`) run anywhere. Outside Docker
Compose, either give the API the hostname `api` on the same network, or build
the web image with `REACT_APP_BACKEND_URL=https://api.example.in` and set the
API's `CORS_ORIGINS` to the web origin.

---

## Checklist before real customer data

`./deploy/doctor.sh` checks the first five on a Docker install.

- [ ] `JWT_SECRET` is long and random (the installer does this)
- [ ] `SEED_MODE=clean`, not `demo`
- [ ] HTTPS in front of the app (`DOMAIN` set)
- [ ] MongoDB is not reachable from the internet (Compose doesn't publish it;
      on Atlas, restrict Network Access)
- [ ] Nightly backups scheduled, copied off the server, and tested once with
      `./deploy/restore.sh … restore_check`
- [ ] The first admin PIN changed after first sign-in
- [ ] `LOGIN_PROFILE_TILES=false` on a shared domain
