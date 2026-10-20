# CRM product architecture — from MADIO's CRM to a commercial product

Written 15 Oct 2026 on `claude/design-system-extraction-5rcdhw`, which is
`main` (8274c82) plus the multi-company SaaS layer, merged and tested
(1,801 backend tests, 73 frontend tests, production build).

## 1. Where the code is — every branch

29 branches, compared with `main` by content (main's history was rewritten
when the web stack was restored, so commit ids alone mislead; see
`docs/BRANCH_REVIEW_2026-10.md`).

| Branch | State vs main | Verdict |
|---|---|---|
| `main` (= `preview`) | the live product: Render API + Cloudflare Pages/Netlify | **base** |
| `claude/design-system-extraction-5rcdhw` | main + SaaS layer (Business Setup, industry packs, India GST rules, plans/trials/seats, platform console, tenant divisions, Docker install) — 0 behind | **merge into main** (PR) |
| `codex/crm-ux-slices` | 3 ahead, 0 behind: sales-journey navigation, Quick add lead, audit fixes | in progress by its owner — merge when they finish |
| `claude/modest-pasteur-mlsd7k` | vendor payouts linked to POs, receipts banked into wallets, typed stock lineage (+291 lines of tests) | **merged into this branch** (17 Oct) — lands with it; then delete |
| `codex/configurable-forms`, `codex/modernize-crm-ui`, `claude/architect-studio-2026-10`, `claude/release-hardening-2026-10`, `claude/madio-crm-context-q7nc4m` | 0 ahead — fully in main | delete |
| 19 branches on the old history line (`staging`, `production`, `New`, `worktree-*`, `feat/*`, `fix/*`, `overnight/*`, `pr/production-merge`, `conflict_220726_0734`, `claude/go-live-*`, `claude/fix-*`, `claude/crm-auth-cross-platform-1ic4uz`, `claude/madio-crm-go-live-px66h5`) | everything useful is in main; what main lacks is retired (Configurator, Requirements, old Sidebar/Dashboard, iteration tests) | delete |
| `codex/extend-crm-into-erp-quotation-engine` | a single-file HTML prototype + SQL migrations | abandoned approach — delete |

Deleting branches is the repository owner's call; nothing above deletes
anything.

## 2. What the product is today

**Stack.** FastAPI + MongoDB (motor) backend, React (CRA + craco + Tailwind,
shadcn/ui, lucide) frontend. 45 backend modules; `server.py` is 14.5k lines
with ~320 routes; 69 pages; 83 tenant-scoped collections.

**Multi-tenancy** (`backend/tenancy.py`). Shared database, `tenant_id` on
every document, one choke point for reads (`tenancy.scope`) and writes
(`tenancy.stamp`), tenant taken from the signed-in user only, fail-closed.
This is the right model for a SMB SaaS: one deployment, cheap per tenant,
strict isolation tested over HTTP.

**Configuration over code.** Per company: divisions (with project checklists
and survey layout), workflows with gates and automations, Flows (no-code
automations with schedules and waits), configurable forms, custom fields,
Master Data picklists, roles and permissions, quotation presets, enabled
modules, branding. Industry packs (`industry_packs.py`) set all of it for
ten Indian trades in one click.

**The spine.** Visitor → Lead → Quotation → Sales Order → Vendor PO →
Delivery → Installation → Payment, with connected records (`relations.py`),
Deal P&L and Company P&L, Cashbook wallets, Tally sync, GST invoices,
Architect Studio / vendor catalogues for showroom selling.

**Commercial layer** (this branch). Business Setup wizard (GSTIN checksum,
state/PAN derivation, bank/UPI), platform console (onboard, plans, trials,
seats, suspension — enforced in `auth.get_current_user`), clean installs
(`SEED_MODE=clean`), one-command Docker install (`deploy/install.sh`).

## 3. Target architecture

```
                 ┌──────────────── Browser / PWA (React) ────────────────┐
                 │ Modern shell · per-company branding · Indian formats  │
                 └───────────────────────────┬───────────────────────────┘
                                             │ same origin /api
┌────────────────────────────────────────────▼──────────────────────────────┐
│ API (FastAPI, stateless, N replicas)                                       │
│  auth + plan gate ─ tenancy.scope/stamp ─ permissions                      │
│  domain routers: sales · delivery · stock · finance · people · catalogue · │
│                  setup/platform · integrations · intelligence              │
│  engines: workflows · flows · forms · quotation · lifecycle/P&L            │
└───────┬──────────────────┬──────────────────┬──────────────────┬──────────┘
        │                  │                  │                  │
   MongoDB (Atlas      File storage       Job runner          Integrations
   or container)       (S3/SharePoint/    (flows, schedules,  WhatsApp · Tally ·
                        volume)            reminders, AI)      GST/IRN · Razorpay
```

Principles, in priority order:

1. **Modular monolith, not microservices.** One deployable keeps hosting at
   ₹0–₹5k/month and operations simple for a small team. Split `server.py`
   into domain routers (`APIRouter` per domain under `backend/routers/`),
   one domain per change, moving code without rewriting it; `tenancy` stays
   the only data choke point. Do this incrementally — never a big-bang.
2. **Configuration, not forks.** Every new customer difference is a setting,
   pack, workflow, form or picklist. A `tenant_id ==` branch in code is a bug.
3. **Fail closed on tenancy and plans**, enforced server-side; the UI only
   hides what the server already refuses.
4. **Deploy anywhere.** The same two images run on a laptop (Compose), a VPS,
   or Render/Atlas; all settings come from the environment (`.env.example`).
5. **India first.** GST (CGST/SGST/IGST, IRN), lakh/crore, IST dates, UPI,
   WhatsApp-first communication, regional languages, DPDP Act.

## 4. The intelligence layer (proposal — needs a decision before building)

"Smart" features, in order of value per rupee:

| Feature | How | Needs an LLM? |
|---|---|---|
| Lead score + next best action on every lead | rules on stage age, follow-up gaps, source conversion, quote value (data already in Analytics) | no |
| Follow-up nudges and stuck-deal alerts | Flows + the follow-up engine (exist) | no |
| Draft WhatsApp follow-ups and quote cover notes in the customer's language | LLM with the lead/quote as context | yes |
| Turn a pasted WhatsApp enquiry / site-visit note into a lead or quote lines | LLM extraction into the existing models | yes |
| "Ask your CRM" — natural-language questions over the company's own data | LLM tool use over the existing read APIs, tenant-scoped | yes |
| Call / visit summary from notes | LLM | yes |

An LLM integration (e.g. the Claude API) sends customer data to a third
party, costs per use, and under the DPDP Act needs the customer company's
consent and a processor agreement. So it should be: **off by default, opted
in per company**, routed only through tenant-scoped reads, metered per company
against its plan, and never trained on. That decision (provider, who pays,
consent wording) belongs to the business before any code is written; the
rule-based features in the first two rows need none of it and can ship first.

## 5. Roadmap

Ready-to-run prompts for each gap are at the repository root
(`prompt_5_…` to `prompt_12_…`, indexed in `docs/SAAS_GAP_ASSESSMENT.md`).

| Phase | Outcome | Work |
|---|---|---|
| 0 — Consolidate (now) | one branch of truth | merge this branch into main; merge `modest-pasteur` and `crm-ux-slices`; delete superseded branches |
| 1 — Sell to the first 10 companies | self-serve trial to paid | prompt 5 (sign-up + Razorpay), 7 (OTP login, own PIN), 9 (white-label), 12 (indexes, rate limits, monitoring) |
| 2 — Indian compliance & reach | daily-use parity with Indian expectations | prompt 6 (WhatsApp per company), 8 (e-invoice IRN, e-way bill, GSTR-1), 10 (languages), 11 (DPDP) |
| 3 — Intelligence | the "smart CRM" story | rule-based lead score + next action (done, `docs/LEAD_SCORING.md`); then the opt-in LLM features above |
| 4 — Scale | 100+ companies | split `server.py` into routers; background job runner; per-tenant usage metering; read replicas |
