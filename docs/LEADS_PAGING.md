# Leads paging

The Leads page used to load every lead the user may see, then search, filter, sort and count in the browser.
With a few thousand leads that is slow on a phone, and once the list-size guard (a separate change) caps a long
list, a browser-side count would silently be wrong.
The page now asks the server for one page at a time, and the server does the filtering, sorting and counting.

## API

`GET /leads?page=1&size=50` (page mode starts whenever `page` is present; without it the endpoint returns the
same full list as before, so the API, exports and other callers are unchanged).

| Param | Meaning |
|---|---|
| `page`, `size` | 1-based page; size 1–200, default 50 |
| `q` | search: name, remarks (and remark history), email, location, phone (digits match any format) |
| `stage` | stage chip; `New` also matches a blank stage |
| `division` | division chip; matches the `divisions` list, else the old `division` field |
| `view` | `all`, `mine_open`, `not_contacted`, `recent` (with `ids=` comma list, at most 100, kept in that order) |
| `columns` | JSON of column filters, same shape the column filter popover uses (text contains, select list incl. `(blank)`, date from/to, number min/max) |
| `custom` | JSON of custom field filters (`{key: text}`), compared as text contains |
| `sort`, `dir` | a known column, `asc`/`desc`; blanks always sort last; ties use the list's own order |
| `facets=stage` | also return `stages: [{stage, count, value}]` for the board, ignoring the stage chip |

Answer: `{rows, total, page, size, value_total[, stages]}`. Unknown columns, bad dates or bad JSON answer 400.

`GET /leads/filter-options` returns the choices for each select column (reference, architect, stage, division,
priority, assigned to), with `(blank)` when some leads have none.

Both endpoints keep every existing rule: tenant scope, the role's own-records scope (`owner_field`), division
visibility, and the financial-year filter.

## Screen

- Table: 50 rows a page with a "51–100 of 4,000" label and Previous / Next. Changing the search, a chip, a column
  filter or the sort goes back to page 1. The header shows the true total and value.
- Board: one small call gets each column's full count and value, then each column loads its first 20 cards with
  "Load more (N more)". Dragging a card still moves its stage.
- Search waits 300 ms after typing so each key press doesn't start a request.

Code: `backend/lead_paging.py` (pure, tested in `tests/test_leads_paging.py`), `_leads_page` and
`lead_filter_options` in `server.py`, `frontend/src/lib/leadsPaging.js`, `pages/Leads.jsx`.

## How Salesforce and Dynamics handle it

| | Salesforce | Dynamics 365 | MADIO |
|---|---|---|---|
| Rows per page | List views load about 50 rows, more as you scroll | Grids show 50 by default (up to 250) with page buttons | 50, Previous / Next |
| Total | Shows "50+ items" until you ask for the full count | Shows "1 – 50 of 5000+" past 5,000 | Always the exact total |
| Filter, search, sort | On the server | On the server | On the server |
| Board (kanban) | Kanban loads per column, with counts and sums per column | Board view per status column, loads more on scroll | Per-column count and value, 20 cards and Load more |

Both page on the server and never cut a list without saying so. MADIO follows the same pattern and shows the exact
total because lead volumes here are small enough to count cheaply with the leads indexes that come with the list-size guard.
