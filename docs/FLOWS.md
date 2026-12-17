# Flows

Admin → **Flows** (`/admin/flows`). A flow watches one type of record and,
when its trigger fires and its conditions hold, runs its steps in order.
Workflows (`/admin/workflows`) still own each record type's stages and stage
gates; flows are the automation layer on top.

## Building a flow
1. **When** (trigger)
   - A record is created · A record is saved · A record enters a stage ·
     A field changes
   - Scheduled: **N days before/after a date field** (e.g. 2 days before a
     quotation's *valid until*, on a lead's *follow-up date*), or **stuck in
     a stage for N days** (counted from `stage_entered_at`).
2. **Only if** (optional): field comparisons (is, is not, contains, >, ≥,
   <, ≤, is empty, is not empty) on any field or the stage; all or any.
3. **Then, in order** (up to 10 steps): create a task · alert a teammate
   (a high-priority task due today) · set a field · assign the owner ·
   WhatsApp the customer (the same templates as everywhere else) · send a
   WhatsApp template (Meta-approved, so it can follow a wait; docs/WHATSAPP.md
   "Follow-ups") · wait N days. Titles and messages take `{name}`, `{record}`, `{stage}` or any
   field such as `{customer}`.

The empty page offers three starting points (quote expiring, stalled
negotiation, big new lead). They fill in the builder and nothing is saved
until you save. **Test on a record** dry-runs a saved flow: it shows whether
each condition holds and what would run, without writing anything.

## How it runs
- Event flows run after every successful save, through the same hook as
  stage history and workflow rules (`run_stage_automation`). That covers
  screens, imports through the API, Convert buttons and quote approval.
- Most steps write directly, so a flow's own changes never trigger flows
  again. **Move to a stage** is the exception: it goes through the stage rules
  and starts the new stage's automations and flows, to a depth of 3
  (`flows.MAX_CHAIN_DEPTH`); a flow that would send a record back and forth
  stops there instead of looping.
- Scheduled flows and waits are checked every 10 minutes on the server's
  background loop; **Run scheduled now** checks this company's at once.
  Each record fires once per occasion. After downtime, a date flow catches
  up for up to 3 days.
- A wait parks the run until its date. Switching the flow off, deleting it,
  or deleting the record cancels the wait.
- Every run is logged (Run log tab) with each step's result. A failing step
  is logged and the rest still run.
- Scheduled runs act as "Flow automation" inside the flow's own company. The
  company comes from the stored flow, never from a request.

Limits: 50 flows per company, 10 conditions, 10 steps, waits up to 90 days,
5 branches of 5 steps in a Decision.

## Decisions, stages, related records, turns and approvals (2026-11-11)
Five more steps, for the things a Salesforce Flow does with its Decision,
Update Records and Assignment elements:

- **Decision (if / else)**: up to 5 branches, each with its own conditions
  (all / any) and up to 5 steps, then an **Otherwise** path. The first branch
  whose conditions hold runs; the rest are skipped. A branch can't hold a wait
  or another Decision, so a run stays a short flat list; a wait *after* the
  Decision works as before. The run log shows the branch taken and each step as
  `Branch name › Create a task`. **Test on a record** names the branch that
  would be taken.
- **Move to a stage**: the record changes stage the way a person would,
  through the company's own stage rules (allowed next stages, required fields,
  the reason a lost deal needs). A move those rules refuse is skipped and
  logged ("skipped: Say why this lead was lost ..."), never forced. Stage
  history, workflow rules and flows for the new stage run as for any move.
- **Update a related record**: sets one field on the record this one points at
  (its customer, project, lead, quotation or sales order, where the record
  carries that link), e.g. a lead over ₹5,00,000 marks its customer
  "Big-ticket buyer". Only fields a flow may set. A missing link, or a record
  that isn't this company's, is skipped. It does not start the related record's
  own flows.
- **Assign the owner: take turns** (`mode: "round_robin"`): a pool of two or
  more people; each new record goes to the next, skipping accounts switched
  off. One counter per company and pool (`rr_cursors`), moved with a single
  atomic update so two saves at once never get the same person.
- **Submit for approval**: sends the record through an Approval process
  (`docs/APPROVALS.md`) and carries on; the process's own actions run when it
  is decided. Skipped, with the reason, when the process is off, the record
  doesn't meet its conditions, or it is already waiting.

The step editors are shared (`components/FlowSteps.jsx`) with the Approval
process builder. Tests: `backend/tests/test_flow_branching.py`.

API (admin only): `GET /api/flows/meta`, `GET/POST /api/flows`,
`PUT/DELETE /api/flows/{id}`, `POST /api/flows/{id}/toggle`,
`POST /api/flows/{id}/test`, `POST /api/flows/run-scheduled`,
`GET /api/flow-runs`. Logic: `backend/flows.py` (pure) and the "Flows"
section of `server.py`. Collections: `flows`, `flow_runs`.
Tests: `backend/tests/test_flows.py`.

## Division packs

Admin → Flows → **Division packs** lists ready flows for each division (`backend/flow_packs.py`):

- **Furniture**: call a new lead the same day and invite them to the Kondapur showroom; chase a quote 2 days
  before it lapses; a quoted lead quiet for 5 days; book delivery as soon as an order comes in.
- **Madio Architectural Plasters**: book a site visit and sample panel for every new lead; chase a quote before it
  lapses; negotiation quiet for 7 days; book the applicator for a new order, then check 3 days later that work
  started.
- **Doors & Windows**: book a site measurement for every new lead; chase a quote before it lapses; check final
  measurements before fabrication, then book installation a week later.

**Add N flows, switched off** saves the pack's flows (`POST /flows/packs/{id}/install`). Every one is off and has
the condition *division is …*, so nothing runs until an admin reads it, adjusts it and turns it on. A pack's flow is
never added twice, and one that watches a stage your workflow no longer has is left out and named. Task titles carry
record numbers and names only, never amounts.

Salesforce ships Flow templates and Dynamics ships ready business process flows by industry; both install, then
edit. We borrowed that per division, and keep each pack flow off until someone turns it on.
