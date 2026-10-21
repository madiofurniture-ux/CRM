# Rollout plan: sister concerns first, then the market

This plan uses only what is already in this codebase. The pieces it uses are
industry packs, bundles, plans, feature flags, per-company branding and the
Docker kit. It is staged so that every company joining makes the product
better for the next one.

## 1. What the product offers today (feature catalogue)

| Area | Features | Where it lives |
| --- | --- | --- |
| **Capture** | Visitors (walk-ins), Quick Add lead, Call Log, phone-match on entry, lead pool for unassigned leads, lead sources from Master Data | Visitors, Leads, Calls |
| **Work the lead** | Follow-ups (overdue / today / upcoming), reminders popup, tasks and meetings, WhatsApp templates, **lead score + next best action** | Follow-ups, Home, Leads |
| **Show & sell** | Catalogues with share links, vendor brochures → Virtual Catalogue (MADIO codes and markup), shortlists, Architect Studio, **Store Walk** (quote on a phone while walking the showroom), picture gallery product picker | Sales → Catalogues, Store Walk |
| **Quote** | One quotation engine with per-division templates, branded PDF per company (MADIO, Lucente charcoal/gold), price lists, GST and amounts in words, quantity price breaks, discount approvals | Quotations, Quote Builder |
| **Deliver** | Sales orders → vendor POs → vendor orders, division checklists, site surveys (rooms / areas / openings), service and warranty tickets, project 360 | Projects & Orders |
| **Money** | Invoices, receipts, Cashbook wallets, money requests, receivables ageing, deal and company P&L before GST, Tally both ways (ingest + push) | Finance |
| **People** | Roles and permissions, attendance, team status (online / meeting / showroom / site), birthdays and anniversaries, family and partner links, incentives | People & Admin |
| **Configure** | Workflows (stages + rules), Flows (automations), forms, custom fields, picklists, divisions + label, feature flags, lead-scoring weights | Setup, Master Data |
| **Run** | Company switcher, platform console, plans, trials and seats, Business Setup, go-live data load, nightly encrypted backup, staging + production pipelines, one-command Docker install | Platform, Admin |

## 2. How it is packaged

| Plan | Who | Users | What is switched on |
| --- | --- | --- | --- |
| Starter | a showroom or a single-trade shop | 5 | Core (leads, customers, follow-ups, calls, quotations, tasks) + one industry pack |
| Growth | a growing dealer or studio | 25 | + bundles from the pack (showroom, partners, projects, vendors, catalogues), lead scoring, Flows |
| Business | multi-division company | 100 | + finance (P&L, Cashbook, Tally), inventory, incentives, workflows per division |
| Enterprise | groups with sister concerns | unlimited | + several companies with a switcher, own branding/domain, on-prem Docker install, backup to their SharePoint |

Industry packs in the codebase:
- Furniture & Home Interiors
- Interior Design & Turnkey Fit-outs
- Paints, Tiles & Building Materials
- Doors, Windows & Fabrication
- Manufacturing & B2B Distribution
- Real Estate & Builders

## 3. Sister-concern rollout (waves)

Each wave goes live only when the previous one has run for two weeks without a
data fix. "Go live" means following the steps in `docs/GO_LIVE_DATA.md`.

| Wave | Company | Setup | Exit check |
| --- | --- | --- | --- |
| 1 | **MADIO Furniture** (Kondapur showroom) | existing tenant; Store Walk, Virtual Catalogue, lead scoring on | every walk-in logged; quotes from Store Walk; follow-ups overdue < 10% |
| 2 | **MADIO MAP** and **MADIO D&W** | same tenant, divisions; MAP gets the areas survey and `gst_extra`; D&W gets the openings survey and the 1.6 markup | first vendor PO → delivery → payment closed on the CRM alone |
| 3 | **Lucente Kitchens** | second company already in place (switcher, own PDF and branding); turn on only what they ask for, through feature flags | Lucente runs a full month without MADIO-specific wording or data |
| 4 | **Partner interior design firm** (roadmap tenant 2) | new company from Platform → Customers, "Interior Design & Turnkey" pack, own login and data | onboarded by the platform console alone, with no code change |

For every wave:
1. Set up the company: Business Setup (GSTIN, state, bank, terms), divisions, picklists and lead-scoring weights.
2. Load its data through Go-live Data (preview → replace, can be undone).
3. Give each salesperson their own login with a Role. Shared logins are for the showroom only.
4. Train for one day, in the order the work happens: lead → follow-up → quote → order → delivery → payment.
5. For the first two weeks, review the Follow-ups and the "Leads to work first" card daily with the manager.

## 4. From sister concerns to the market

| Step | Outcome | Work (prompts at repository root) |
| --- | --- | --- |
| A | Self-serve trial to paid | sign-up + Razorpay (prompt 5), OTP login (prompt 7), white-label domain (prompt 9) |
| B | Indian compliance | WhatsApp per company (6), e-invoice / e-way bill / GSTR-1 (8), DPDP consent and export (11) |
| C | Reach | Telugu / Hindi interface (10), mobile-first Store Walk and Follow-ups as a PWA |
| D | Scale | indexes, rate limits and monitoring (12), split `server.py` into routers, background jobs |
| E | Intelligence (opt-in) | LLM features, waiting on your decision about the provider, cost and DPDP consent. The rule-based score stays the default. |

## 5. Things that need your decision
- **LLM provider and budget** for opt-in AI (call summaries, WhatsApp drafts). Off until you decide.
- **Pricing in ₹** per plan. The plan limits are in `backend/plans.py`; no prices are set yet.
- **Lucente's wish list.** Each item becomes a feature flag, not a fork.
- **Partner firm timing.** Wave 4 needs their data in the Go-live spreadsheet format.
