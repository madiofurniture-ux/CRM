# Configurable forms (Quick Add / Detailed Edit)

Status: **Leads, Customers and Projects.** The engine (`backend/forms.py`) and routes are generic by module; `lead` and `customer` are registered
in `forms.MODULES`, each with a `normalize_*_configured` wrapper that calls `apply_form_rules` first. Other modules are *inventoried* below but not wired. Extend one module at a time after review.

## 1. Audit — what exists today

| Area | Source of truth | Validation | Configurable now? |
|---|---|---|---|
| Leads | `models.LeadBase/LeadCreate`; `server.normalize_lead`; `make_crud("leads")` | model + normalize (phone format/uniqueness, email, division, priority, follow-up date) | **Yes (this slice)** |
| Customers | `models.CustomerCreate`; `normalize_customer_configured` | model + normalize (phone format and uniqueness, server-assigned `code`) | **Yes** — protected: code, balance, lifetime_value, first_sale_id, customer_since, lead_id, stage, lat/lng, team_id |
| Projects | `models.ProjectCreate`; `POST/PUT /projects` call `apply_form_rules`; costing via `PUT /projects/{id}/costing` | model + role/financial gates (`_may_see_project_financials`) | **Yes (Detailed Edit + rules on create/edit; no Quick Add)** — protected: number, customer, division, phone, all money, partner, quote/sale/lead links, owner/manager, milestones |
| Furniture | inventory (`InventoryCreate`) and virtual catalogue items (`virtual_items`) attributes | model + picklists | Not wired; catalogue attributes already admin-managed |
| Doors & Windows | `DWSurveyCreate`, `DWOpeningCreate` (room, type, w, h, qty, frame, glass, mesh, lintel, hardware finish, handle position, notes) | model + picklists (`PICKLIST_FIELDS`) | Not wired; areas/pricing derive server-side |
| MAP | `SiteSurveyCreate`, project partner (applicator) fields | model | Not wired |
| Quotations | `QuoteCreate`/`QuoteLineCreate`, `quotation_templates.py` division presets | server totals (`_refresh_quote_totals`), approval lock, numbering | **Layout/descriptive only, later.** Pricing, tax, discount, approval, numbering, status are protected |
| Architect Studio / moodboards | `studio.py` | server-validated | Not wired; architect-facing, so no financial fields ever |

Existing mechanisms that this design **reuses rather than duplicates**:

* **Custom fields** (`custom_field_defs`, `custom_fields` dict on lead/customer/project) — the only metadata-backed extra
  attributes. A form can place them (`custom:<key>`); it does not create new storage.
* **Workflow stage gates** (`tenancy` stage schema `required_fields`, `workflow_rules.missing_required`) — unchanged. They
  decide what a *stage move* needs; forms decide what a *save* needs. Both apply; neither loosens the other.
* **Picklists** (`_check_picklists`) — unchanged, still run after the form rules.

## 2. Lead field inventory (`LeadCreate`, 29 fields)

| Field | Type | Model | Class | Notes |
|---|---|---|---|---|
| name | text | required | configurable (cannot be made optional) | |
| phone | phone | required | configurable (cannot be made optional) | normalised + de-duplicated by `normalize_lead` |
| source | select | required | configurable (cannot be made optional) | non-Architect source clears the architect picker |
| reference | text | required | configurable, auto-filled from source | |
| date | date | required | configurable, auto-filled with today | |
| division | select | optional | configurable | also selects which form version applies |
| requirement, location, next_action, remarks | text/textarea | optional | configurable | trimmed server-side |
| email, whatsapp | email/phone | optional | configurable | validated by `normalize_lead` |
| value | number | optional | configurable (shown as **Budget**) | expected deal size, not a price/margin |
| priority | select | optional | configurable | Low/Medium/High/Hot enforced by model code |
| follow_up_date | date | optional | configurable | drives the follow-up task |
| confidence_level | number | optional | configurable | |
| custom_fields.* | per definition | optional | configurable | validated against `custom_field_defs` |
| customer_id, project_id, visitor_id, architect_id/name | link | optional | **protected** | set by pickers/`relations.link` |
| stage, stage_history, stage_entered_at | workflow | optional | **protected** | workflow engine only |
| assigned_to, assigned_to_id, attended_by, team_id | ownership | optional | **protected** | existing assignment UI/permissions |
| remarks_history, log, shortlist | history | optional | **protected** | server-stamped |
| id, tenant_id, created_at, … | system | — | **protected** | |

Customers and Projects: identifiers (`code`, `project_no`), links (`lead_id`, `quote_id`, `sale_id`, `customer_id`), ownership
(`sales_rep_id`, `team_id`), money (`value`, `tax_total`, `paid`, `costing`, `incentive_total`, `budgeted_petty_cash`,
`lifetime_value`, `balance`, `estimated_value`, `next_payment_due`), history (`log`, `milestones`) and partner fields are protected
(`forms.PROTECTED`). Remaining descriptive fields (address, GSTIN, gender, alt contact, site address, dates, remarks, project type…)
are candidates when each module is wired.

## 3. Data model — `form_configs`

One row per tenant + module + division (`""` = all divisions). Tenant-scoped (`TENANT_COLLECTIONS`, `tenancy.scope/stamp`).

```
{ id, tenant_id, module, division, status: draft|published|superseded, version, note,
  config: { sections:[{id,label,order}],
            fields:[{key, source: builtin|custom, label, help, type, quick, detail, required, section, order,
                     default, options[], min, max, max_length, readonly, enabled,
                     visible_roles[], edit_roles[], show_if, required_if, auto}] },
  created_by, created_at, updated_at, published_by, published_at }
```

Conditions: `{field, op: eq|ne|in|nonblank|blank, value}`. Limits: 60 fields, 12 sections, 50 options per list.

Schema change: **one new collection, no change to existing documents, no migration.** Rollback: stop publishing (or restore an
earlier version); deleting the collection returns every module to its built-in behaviour.

## 4. Behaviour and security rules

* No published form → no effect (exactly the pre-existing save path).
* Server enforcement is in `normalize_lead_configured` (runs before `normalize_lead`, on the raw payload): read-only and Role edit
  limits → 403; required / conditional / option / number-range rules → 422. Fields the person did not change are not judged, so
  editing one field never trips over a newly-required field on an older record. Creating checks the whole record.
* A field hidden by a condition cannot be filled through the API either (422).
* `custom_fields` are merged (omitted keys keep their values; `null` removes one); unknown keys are refused.
* Config cannot name a protected or non-existent field, make a model-required field optional/disabled, or require a field that
  is neither on Quick Add nor has a default. Roles named in rules must exist.
* Only administrators read the builder data or save/publish/restore/discard. Every change is written to `audit_log`
  (`form.draft_saved`, `form.published`, `form.restored`, `form.draft_discarded`).
* Disabling or hiding a field never deletes stored values.
* Master Data choices (`_form_master_data` in `GET /forms/{module}/config`): a built-in field with no Form Builder choices
  becomes a dropdown from Master Data: a `PICKLIST_FIELDS` field (lead Source → Lead sources, project Project type) takes the
  company's list, the division field the company's divisions (Business Settings), and lead Priority Low/Medium/High/Hot. The
  response marks these `options_source`. Choices set in the Form Builder win, and an empty Master Data list leaves free text.
  A value an older record holds that is no longer on the list stays shown in the dropdown. These Master Data fields
  render as a type-to-filter picker (`SearchSelect`), as does Source on the full New Lead form.

**Limits (honest):** role "visible" is a presentation control. The Leads API still returns the whole lead to anyone allowed to view
leads; confidential data (landing price, margins) is protected by the existing redaction, not by forms, and cannot be placed on a
form. Restore copies an older version into the draft; it goes live only when published.

## 5. Initial MADIO Leads layout (proposal — not published automatically)

Quick Add: name, phone, division, source, requirement (reference and enquiry date auto-filled).
Detailed Edit: Contact (email, WhatsApp, location), Requirement (Budget, priority), Follow-up (date, next action, confidence),
Notes (remarks). Every key exists in `LeadCreate`; nothing was invented. Not seeded into any tenant: an admin reviews and
publishes it in the builder.

## 6. Initial MADIO Customers layout (proposal — not published automatically)

Quick Add: name, phone, division, email. Detailed Edit: Contact (company, alternate contact and phone), Address and site (address,
Google Maps link, GSTIN), Other (source, gender, confidence, remarks). Every key exists in `CustomerCreate`. The customer number,
balances and lifetime value are server-owned and cannot be placed on a form.

## 7. Projects

Projects are created from a customer and often a quote, so Quick Add is not offered (`quick_create: False`); the form drives Detailed
Edit, and its rules also bind creation and edits through the existing New Project screen. Configurable: project name, type, site
address, start / expected completion / completion dates, remarks, custom fields. Money, partner, number, customer and division stay
with their own validated routes (`MODULES["project"]["protected"]`).

## 8. Dates

A new record opens with today in every empty date field (`lib/forms.js` for configurable forms; the Lead, Project, Task, Call,
Invoice, Purchase Order, Manufacturer Order and Service create forms directly). Exceptions: completion and delivery dates (a
default would mark new work as finished), and the follow-up date on a timeline note (a default would reschedule the follow-up on
every note). Editing never fills a date.
