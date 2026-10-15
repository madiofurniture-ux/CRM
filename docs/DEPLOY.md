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
./deploy/install.sh "Sunrise Interiors"        # your company's name
```

The installer:

1. writes `.env` from `.env.example` with a random `JWT_SECRET`, a random
   6-digit admin PIN, your company id/name, and `SEED_MODE=clean` (one admin,
   no sample data);
2. runs `docker compose up -d --build` — three containers: **mongo** (data on
   the `mongo-data` volume), **api** (FastAPI; uploads on the `uploads`
   volume), **web** (nginx: the app, with `/api` proxied to the API);
3. waits for `GET /api/health` and prints the address and first login.

Then sign in ("Sign in with your username" → `admin` + the PIN) and open
**Admin → Business Setup**: GSTIN and address, industry, modules.

**Settings** live in `.env` (every one is documented in `.env.example`).
Branding (`PRODUCT_NAME`, `LOGO_LETTER`, `HERO_*`) is baked into the web image,
so after changing it run `docker compose up -d --build web`.

**HTTPS on a domain.** Point a DNS record at the server, then put a TLS proxy
in front of port `HTTP_PORT`. The least effort is Caddy:

```
crm.example.in {
    reverse_proxy 127.0.0.1:8080
}
```

(or a Cloudflare Tunnel, which also works on an office PC with no public IP).

**Upgrades:** `git pull && docker compose up -d --build`. Data stays on the
volumes.

**Backups:** `docker compose exec mongo mongodump --archive --gzip > crm-$(date +%F).gz`
nightly (cron), plus the `uploads` volume; restore with
`mongorestore --archive --gzip`. See also `docs/BACKUP_RESTORE.md`.

**Logs:** `docker compose logs -f api`.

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

- [ ] `JWT_SECRET` is long and random (the installer does this)
- [ ] MongoDB is not reachable from the internet (Compose doesn't publish it;
      on Atlas, restrict Network Access)
- [ ] HTTPS in front of the app
- [ ] Nightly backups tested by restoring once
- [ ] The first admin PIN changed after first sign-in
- [ ] `LOGIN_PROFILE_TILES=false` on a shared domain
