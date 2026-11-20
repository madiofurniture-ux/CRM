# List views (Leads, Customers)

Salesforce-style list views on the Leads and Customers lists: a switcher above the list
("LEADS / All leads ▾"), a gear menu to save, rename, share or delete a view, and the table / board
(Kanban) toggle beside it.

## What people see

| List | Built-in views | Board columns |
|---|---|---|
| Leads | Recently viewed, My open leads, All leads | the lead workflow's stages (as before) |
| Customers | Recently viewed, Open customers, Balance due, All customers | the customer workflow's stages (Prospect / Active / Dormant by default), plus any older stage still on a record |

- **Recently viewed**: the records this person opened lately, newest first (up to 50 per list). A lead counts
  as opened from its record page (`/leads/:id`), its edit form or its detailed form; a customer from the customer page,
  its edit forms or its projects drawer.
- **My open leads**: assigned to me (`assigned_to_id`, else the name in `assigned_to` on older rows) and not
  in a closed stage (won or lost, from the workflow's `terminal` flag).
- **Open customers**: leaves out closed stages that aren't won (Dormant by default). Customers carry no
  owner, so there is no "My customers".
- **Balance due**: `balance` above zero.
- A first visit opens "All …", as the list did before. The chosen view is remembered per browser.
- Choosing a built-in view clears the filters and keeps the layout. Choosing a saved view brings back its
  filters and its layout.
- When the filters no longer match the chosen view, the switcher says "Filtered · not saved" and the gear
  menu offers Save changes (own views), Reset / Clear filters and Save as new view.
- A saved view keeps the starting built-in (`scope`), the division / stage selects, the custom-field
  selects and the column filters, plus the layout. It does not keep the search box.
- Board drag changes the stage through the record's normal save, so workflow rules still apply; on a phone
  each customer card has a stage select instead.

## Who may do what

- Anyone signed in saves private views and sees their own plus the shared ones.
- Only an administrator shares a view with everyone (create with `shared: true`, or Share in the gear menu),
  so the switcher doesn't fill up with everyone's stray presets (the reason the old "Save view" chips were
  removed). An administrator can rename or delete any view in the company; others only their own.
- Neither a saved view nor a recent view holds record data: the screen applies them to the rows the
  person's own list already returned, so they never show a record the person couldn't read.

## API

- `GET /saved-views?entity=leads|customers`: own + shared, each with `mine` and `can_edit`.
- `POST /saved-views` `{entity, name, filters, layout: table|board, shared}`; `PUT /saved-views/{id}`
  (any of name / filters / layout / shared); `DELETE /saved-views/{id}`.
- `GET /recent-views?entity=` → `[{record_id, viewed_at}]` for the signed-in person;
  `POST /recent-views` `{entity, record_id}` (entities in `server.RECENT_VIEW_ENTITIES`; the oldest beyond
  `RECENT_VIEWS_KEPT` are dropped). Collection `recent_views` (tenant-scoped, one row per person + list +
  record).

## Code

- `backend/server.py` "List views" block, `models.SavedView*`, `RecentViewCreate`; tests
  `backend/tests/test_list_views.py`.
- `frontend/src/hooks/useListViews.js` (views, recent ids, `viewIsDirty`, `recentRows`),
  `frontend/src/components/ListViewPicker.jsx` (+ test), wired in `pages/Leads.jsx`,
  `pages/Customers.jsx` and `pages/CustomerPage.jsx`.
- Adding another list: add its entity to `RECENT_VIEW_ENTITIES`, define its built-ins on the page, mount
  `ListViewPicker`, and call `markViewed` where a record opens.
