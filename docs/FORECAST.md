# Sales forecast (2026-12-19)

**Where:** Sales app → Quotes strip → **Forecast** (`/forecast`, `frontend/src/pages/Forecast.jsx`). Read with the
Quotations grant, the same one the Deals board uses. Server: `GET /api/forecast`, `GET|PUT /api/forecast/targets`
(`backend/server.py`), maths in `backend/forecast.py`.

## What it shows

The deals on the Deals board (opportunities: one lead and one division, counted at its primary quotation), by the month
they should close, for the next 3, 6 or 12 months. Filters: division and owner.

| Column | Meaning |
|---|---|
| Won | Deals won in that month (by the day the deal closed) |
| Commit | Open deals closing that month at 70% chance or more |
| Best case | Open deals at 50-69% |
| Pipeline | Other open deals |
| Forecast | Won + each open deal's value × its chance |
| Target / Gap | The month's sales target and how far the forecast is short of it (or over) |

- A deal's **month** is its primary quotation's valid-until date (the deal's expected close).
- Its **chance** is the rep's confidence on the quotation when set, else its stage's chance on Admin → Workflows
  (New 10, Qualified 30, Quoted 50, Negotiation 70 by default).
- **Open deals to update:** open deals whose close date has passed, or that have none, are listed apart with their
  value, so a rep extends the quotation or marks the deal won or lost. They are left out of the months, so an expired
  quotation never props up a forecast.

## Targets

Monthly sales targets live in the `sales_targets` settings row: a company figure per month and, optionally, one per
division. With a division filter the division's own target is used; with none, the company figure, or the division
figures added up when there is no company figure. Amounts accept lakh / crore shorthand (15L, 1.2Cr).

- Only the **admin and promoters** (`_is_promoter`) see the **Targets** button and can read or change targets
  (`403` for everyone else). Every save is in the activity log.
- Targets are shown on the forecast only to people who see all quotations (admin, promoters, or an all-scope role), and
  not when the owner filter is on, so a rep's own forecast is never held against the company figure.

## How Salesforce and Dynamics do it

| | Salesforce (Collaborative Forecasts) | Dynamics 365 Sales (Forecasting) | MADIO CRM |
|---|---|---|---|
| Categories | Closed, Commit, Best Case, Pipeline, Omitted, mapped from the stage | Won, Committed, Best case, Pipeline, Omitted, a field on the opportunity | Won, Commit, Best case, Pipeline from the chance; stale deals listed apart instead of Omitted |
| Period | Month or quarter, by close date | Month or quarter, by est. close date | Month, by the quotation's valid-until date |
| Quota / target | Quotas per user per period (Forecasts Quotas) | Quota per user or territory in the forecast set-up | Company and division targets per month (per-person quotas not yet) |
| Weighted | Expected revenue = amount × probability | Weighted revenue column | Forecast = Won + value × chance |
| Roll-up | Manager hierarchy, manual adjustments | Hierarchy or territory roll-up, adjustments, snapshots | Filters by division and owner; no manual adjustments or snapshots yet |

Next steps if wanted: per-person quotas, a manager's adjustment column, and a monthly snapshot to compare the forecast
with what actually closed.

Tests: `backend/tests/test_forecast.py`, `backend/tests/test_forecast_api.py`, `frontend/src/pages/Forecast.test.jsx`.
