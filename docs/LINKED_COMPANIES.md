# Second company (Lucente Kitchens) and the company switcher

Lucente Kitchens is a **separate company (tenant)** on the same CRM. It has its own customers, quotations, stock,
staff and settings, and nothing is shared with MADIO. This is the same multi-tenancy as any other company
(`backend/tenancy.py`), not a second app.

## Adding the company (platform owner)
Admin → Business Settings (`/admin/business`) → **Companies on this CRM** → *Add company* (`POST /tenants`,
MADIO admins only). The form comes prefilled for Lucente:
- id `lucente`, first admin `lucente-admin` (the PIN is shown once);
- colours `#2B2B2B` / `#C9A55C` (`primary_color` re-themes the app when signed in to Lucente);
- divisions `Kitchens: Lucente Kitchens`, `Wardrobes: Lucente Wardrobes` (stored as that company's
  `business_profiles` row).

## Linked accounts and switching
A person who works for both companies has **one account in each**. The platform owner links the two usernames
(`POST /platform/account-links`, list `GET`, unlink `DELETE /platform/account-links/{a}/{b}`):
- both accounts must be active personal logins in different companies (not shared role logins), at most 5 links each;
- the link is stored both ways in `users.linked_user_ids`; switching needs it on both sides.

Linked people see a company switcher next to the logo (`components/OrgSwitcher.jsx`; nobody else sees it).
`GET /auth/linked-accounts` lists the targets, and `POST /auth/switch/{user_id}` issues a normal sign-in token for
the linked account; the app then reloads. The tenant still comes only from the user record, so after switching
every query is scoped to the other company. Each switch is audited in both companies (`account.switched_out` /
`account.switched_in`).

## Lucente quotation format
`quotation_templates.py`, `COMPANY_PRESETS["lucente"]`, divisions *Kitchens* and *Wardrobes* (aliases: kitchen,
modular kitchen, wardrobe…):
- catalogue layout in mm;
- each line shows Size (W × D × H mm), Carcass, Shutter / Finish (its own column) and Hardware;
- GST 18% on top, validity 15 days;
- header: Lucente logo (`backend/assets/brand/lucente/kitchens.png`), "The Art Of Contemporary Living", the Madhapur
  address, email and website, in charcoal and gold (preset `pdf_colors`; any company can set its own);
- payment plan: **50% advance with order, 40% on material readiness, 10% after installation & handover**.

Phone, GSTIN, bank details and standard terms are still blank until Lucente provides them; add them to the preset
(`COMPANY_PRESETS["lucente"]`) or set them in Master Data → Quotations once signed in to Lucente.

Tests: `backend/tests/test_linked_companies.py`.
