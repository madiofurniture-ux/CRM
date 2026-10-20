# Lead scoring and next best action

Rule-based: no AI, no outside service, no customer data leaves the CRM.

## What a salesperson sees
- **Leads list**: each open lead shows a badge such as `82 · Hot`. Click it to
  see every point behind the number and the next best action. A "Score" filter
  (Hot / Warm / Cool / Cold) narrows the list. When a lead has no typed next
  action, the follow-up column shows the suggested one.
- **Home**: a "Leads to work first" card lists the highest-scoring leads, each
  with its next step and owner, plus counts per grade.

## How the score is built (0–100)
| Family | Signals |
| --- | --- |
| Fit | deal size (lead value or largest quote), warm source (Referral, Architect, Walk-in…), architect linked, requirement captured, email/address given |
| Intent | showroom visit (visitor lineage or Walk-in), shortlisted products, quotation sent, last call outcome (by lead or phone), rep confidence, priority, stage |
| Freshness | last touch (log, remarks, quotes, calls, edits), overdue follow-up, old with no quotation |

Won and Lost leads are not scored. Grades default to Hot ≥ 70, Warm ≥ 45, Cool ≥ 25.

## Next best action (first rule that applies)
Assign an owner → get the phone number → follow up (overdue) → call back →
make the first call → quote the shortlist → chase the quotation → invite to the
showroom / site visit → re-engage on WhatsApp → send a quotation → set a
follow-up date → keep in touch as planned.

## Configuring
Master Data → Lead scoring (admin). The rules are stored per company in
`settings` key `lead_scoring` and merged over `DEFAULT_RULES`. Scores are
computed on read, so a change re-scores every lead at once and nothing is migrated.

## Code
- `backend/lead_scoring.py`: the pure engine (`score_lead`, `next_action`, `rules`, `clean_rules`)
- `server.py` "Lead scoring" block:
  - `GET /api/leads/scores` (open leads in the caller's scope, plus grade counts and the top 10)
  - `GET /api/leads/{id}/score` (the reasons for one lead)
  - `GET`/`PUT /api/lead-scoring/rules`
- Frontend: `components/LeadScoreBadge.jsx`, `HotLeadsWidget.jsx`, `LeadScoringManager.jsx`
- Tests: `backend/tests/test_lead_scoring.py`, `frontend/src/components/HotLeadsWidget.test.jsx`
