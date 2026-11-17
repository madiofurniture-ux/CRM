# Approval processes

Tenant-built sign-off chains, in the spirit of Salesforce Approval Processes.
The fixed approvals stay as they are (a quotation discount over the company's
limit, a purchase order over ₹1,00,000: `_quote_approval`, `lc.po_needs_approval`);
this is for the rules a company writes itself.

## For an administrator: Flows → Approval processes
A process belongs to one kind of record (visitor, lead, customer, quotation,
sales order, project, vendor order, purchase order, invoice, product, task) and has

1. **Can be sent only if**: entry conditions (the same comparisons a flow uses).
2. **Who approves, in order**: 1 to 5 steps. Each step is one of: a named
   person, anyone holding a Role, the submitter's manager (the account's
   "reports to"), the record owner's manager, or any administrator.
3. **When it is approved, then**: up to 8 actions: create a task, alert a
   teammate, set a field, move to a stage, update a related record, assign the
   owner, message the customer.
4. **When it is rejected, then**: the same kinds of action.
5. Whether the sender may take a waiting request back.

Switching a process off stops new requests; deleting it leaves requests already
sent to finish, because each carries a copy of its steps and actions.

## For everyone
- **On the record**: leads, projects, quotations (workspace) and purchase orders
  show an *Approval* bar: the latest request's status, "Send for approval" when
  an active process fits (pick one if several do, add a note), Approve / Reject
  when it is your turn, "Take it back" for the sender, and the history.
- **Items to Approve** (`/items-to-approve`, My Day): *Waiting for me*, *I sent*,
  and *All* (your own, or the company's for an administrator), with a status
  filter. Open one to see the history and decide.
- Each person who may decide gets a task "Approve: ..." in their Daily Planner;
  it closes when the step is decided or the request is taken back.

## Rules the server enforces
- Only someone the current step names, or an administrator, can decide it
  (an administrator's decision is marked "as administrator"). Rejecting needs a
  reason. A decision on a step that has already moved is refused (409): one
  writer wins, whether it is a double click or two people at once.
- One request at a time per record. A record must meet the entry conditions and
  be visible to the sender (their Role's module, scope and divisions).
- If no one can be found for a step (a manager that isn't set, a person who left),
  the administrators are asked and the request says so, so a step is never a dead end.
- Someone approving their own request is allowed and recorded (`self_approved`).
- The record may be edited while it waits; the inbox warns when it was edited
  after it was sent. If it is deleted, the request is closed on the next decision.
- The finishing actions run as the automation engine inside the company, named
  after who decided ("Admin (approval: Large quotation)"), through the same step
  runner as Flows. A move to a stage the company's rules refuse is skipped and
  logged on the request (`action_log`), and the other actions still run.

## Where it lives
`backend/approvals.py` (pure: validation and the request's state machine),
the "Approval processes" block of `server.py`, collections `approval_processes`
and `approval_requests` (both tenant collections), the page module `approvals`
(open to every signed-in person: the server decides who may decide what).
Frontend: `pages/Approvals.jsx`, `components/ApprovalBar.jsx`,
`components/ApprovalProcesses.jsx` (builder), `components/FlowSteps.jsx`.

API: admin: `GET /api/approval-processes/meta`, `GET/POST /api/approval-processes`,
`PUT/DELETE /api/approval-processes/{id}`, `POST .../{id}/toggle`. Anyone
signed in: `GET /api/approvals/record/{entity}/{id}`, `POST /api/approvals/submit`,
`GET /api/approvals/mine?view=waiting|submitted|all&status=`, `GET /api/approvals/count`,
`POST /api/approvals/{id}/decide`, `POST /api/approvals/{id}/recall`.
Tests: `backend/tests/test_approvals.py`.

## Not built yet
Delegation / out-of-office, approving from the notification, parallel approvers
("any two of these"), locking the record while it waits, and the bar on more
screens (sales orders, invoices).
