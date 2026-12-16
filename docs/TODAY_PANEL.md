# Today panel on Home

The first thing on Home for anyone who works with leads, walk-ins or quotations: what needs this person now, as one
row of tiles, each opening the list behind it.

| Tile | Source | Opens |
|---|---|---|
| Follow-ups due (overdue + today) | `GET /followups/summary` | Follow-ups, Overdue (Today when nothing is overdue) |
| Going cold (count and value at stake) | `GET /followups/going-cold` | Follow-ups, Going cold |
| Waiting for your approval | `GET /approvals/count` | Items to approve |
| Payments overdue (invoices past the due date) | `GET /finance/receivables?basis=due` | Outstanding |
| Low stock (and how many are out) | `GET /inventory/low-stock` | Stock, low-stock filter (`/inventory?low=1`) |

Rules:

- A tile is asked for only when the person can open the page it links to, and a tile whose source refuses or fails is
  left out quietly. Someone with none of these screens sees no panel.
- Tiles that need action are outlined and the header says how many need the person ("3 need you"), or "All clear".
- Every number comes from the same endpoint as the page it opens, so the two always agree. No new endpoint, nothing
  stored.

Code: `frontend/src/components/home/TodayPanel.jsx` (placed by `pages/HomeDashboards.jsx` above either dashboard view),
test in `TodayPanel.test.jsx`.

## How Salesforce and Dynamics do it

- **Salesforce Lightning Home** has "Today's Tasks", "Today's Events" and the Assistant, which lists overdue tasks,
  leads assigned today and deals with no activity.
- **Dynamics 365 Sales** has the sales accelerator work list and "Up next", which line up each seller's calls, emails
  and follow-ups for the day.

MADIO's panel is the same idea, made for a furniture and interiors business: it adds payments overdue and low stock,
which a showroom manager watches every day, and every tile opens the existing list instead of a new screen.

## Log Visitor shortcut

Walk-ins are logged every day, so a **Log Visitor** button sits at the top of every launch page: Home (beside the
dashboard strip, above Today), Start here and the Accounts desk. It opens `/visitors?new=1`, where the Visitors page
opens the Log Visitor form at once (attended by whoever is logging it) and tidies the address so Back or a refresh
doesn't open it again. It shows only to logins with the Visitors **create** grant (`canDo("visitors", "create")`),
the same check the form itself relies on. Borrowed from Salesforce's Home quick actions and Dynamics 365's "+" quick
create: the everyday new record is one tap from the first screen, not two menus deep.
Files: `components/home/LogVisitorShortcut.jsx`, `pages/Visitors.jsx` (`?new=1`).
