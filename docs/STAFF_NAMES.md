# Staff names on records

## The problem

The scorecard ("Scorecard by person") grouped walk-ins, leads, quotations and orders by the person's name exactly as it
was stored. Records loaded from the enquiry book carry whatever was typed in its "Attend person" column, so one person
showed up under many rows: a short form, the same short form with dots or a trailing space, the full name, and joint
entries such as "A/B", "A and B", "A\B", "B/ A". Spreadsheet errors ("#NAME?") and stray letters got rows of their own.

## How Salesforce and Dynamics 365 do it

| | Salesforce | Dynamics 365 | This CRM |
|---|---|---|---|
| Who owns a record | `OwnerId`, a lookup to a User; never free text | Owner, a lookup to a User or Team | Owner name + account id (`record_owners.py`), picked from the staff list |
| Shared credit | Opportunity Splits: each team member's % of the amount, adding up to 100; Opportunity Team for who worked on it | Sales team / connection roles on the opportunity | `team_credit`: up to 3 people, owner included, whole % adding up to 100 |
| Reports | Team-selling reports count a deal for each member; split reports share the amount | Same | Scorecard counts a shared record for each person, money by share |
| Old data | Data import maps names to User ids before load | Same | One-off mapping, owner-confirmed, with undo |
| People who left | Deactivated users stay as owners of their old records; no licence, no sign-in | Disabled users stay as owners | `no_login` accounts: switched off, no password, keep their records and credit |

We chose the Salesforce shape: it is the closer fit for a showroom where two people often attend a walk-in together, and
the split percentage answers "whose sale is it" for incentives without a second owner field.

## On save (`staff_names.shape_owner`, run from `server._stamp_owner_id`)

For walk-ins (`attend_person`), leads (`assigned_to`), quotations and orders (`by_user`):

- a name picked from the staff list is kept with its account id (as before, `record_owners.stamp`);
- a confirmed old spelling (settings `staff_names.aliases`) is saved as the account's name and id;
- a joint entry whose people are all known ("A/B", "A and B") is saved with the first person as owner and
  `team_credit` shared evenly (50/50, or 34/33/33);
- a spelling confirmed as nobody ("#NAME?") is saved blank, which reads as Unassigned;
- `team_credit` sent by the form is checked: active staff only (no shared logins), each person once, at most three,
  shares adding up to 100, the owner in it. Resending the same list with another edit is not a change;
- when the owner changes and the stored team doesn't include the new owner, the team is dropped;
- anything else typed is left as it is, unless the company has turned **strict names** on (settings
  `staff_names.strict`): then a new name that is no staff account is refused with "Pick the person handling it from the
  team list". A name the record already had can be saved again unchanged.

The forms (Walk-ins, Leads, Quotations) show "+ Share credit with someone" under the person handling it
(`components/TeamCredit.jsx`): up to two more people, each with a share; the person handling it keeps the rest.

## The scorecard (`dashboard_scorecard.people`)

One row per staff account: a record's people come from `team_credit` when it has one, else the owner's account id
(shown under the account's current name), else the typed name read through the confirmed spellings, else the typed name
as it is. A shared record counts in full for each person on it (walk-ins, leads, quotations, follow-ups); quotation
value, won value, order value and collected are split by each person's share. `shared` counts each person's shared
records and shows under their name. Clicking a cell opens every record credited to that person; the drill-down's owner
column lists everyone on a shared record ("A & B").

## Folding the old records in (`backend/tools/staff_names_migrate.py`)

Not run automatically. The owner confirms which person each old spelling means; the mapping file names staff as their
accounts are named (`[]` = nobody). Dry run by default: it lists, per collection, each spelling and what it becomes, and
the spellings the mapping doesn't cover. `--apply` changes the records, keeping the typed value in `owner_was` and each
record's previous values in `staff_name_migrations`, renames commission payouts paid to one person, and saves the
mapping as the company's aliases. `--strict` turns strict names on at the same time. `--undo RUN_ID` puts the records
back, removes the accounts the run made and restores the name settings from before the run.

`no_login` in the mapping names people who keep their records but have no sign-in (staff who left, partners without a
CRM login). Each gets a switched-off account with no password unless one with that name already exists, so their old
walk-ins, leads and sales stay on the scorecard under their own name instead of going to Unassigned. A switched-off
person can stay on an old record's shared credit when it is edited, but can't be picked for new work. An admin can give
one a sign-in later.

MADIO's mapping is `backend/tools/staff_names_mapping.json` (the owner's answers of 13 Dec 2026).

The same work runs from the admin screen **Staff names cleanup** (`/admin/staff-names`, linked from Data Health), so it
needs no database shell: `GET /api/admin/staff-names/cleanup` is the trial run (counts and each spelling's change, nothing
written), `POST` applies it and returns the run id, and `POST .../undo {run_id}` puts it back. Admins only, the caller's
own company only, and only a company with a confirmed mapping (today the default company). Strict names stay off there.
The code is `backend/staff_names_migration.py`; the command-line tool is a wrapper around it.

Order of work: confirm the mapping with the owner; take a backup; dry run against production and check the lists;
apply; check the scorecard; turn strict names on once nobody types names any more.
