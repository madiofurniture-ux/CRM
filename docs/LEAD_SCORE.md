# Lead score with next step

Every open lead carries a score from 0 to 100, a band (Hot, Warm or Cold), the three reasons that moved it most, and
one suggested next step. Won and lost leads have none.

Where it shows:

- **Leads list and board:** a small chip next to the name (`Hot · 78`). Hover it for the reasons and the next step.
- **Lead page:** the chip in the highlights strip, and a "Lead score" card on the side with a bar, the next step and
  the reasons.

The server works it out each time a lead is read (`GET /leads` pages, `GET /leads/{id}/context`), so it is never
stale and nothing is stored. Code: `backend/lead_score.py`, tests in `backend/tests/test_lead_score.py`.

## How the score is made

It starts at 10 plus half the stage's win probability from the company's lead workflow (New 10, Contacted 20,
Qualified 30, Quoted 50, Negotiation 70), then adds or takes away:

| Signal | Points |
|---|---|
| Came through an architect, referral, existing or repeat customer, builder or designer | +15 (+5 more if the architect came in person) |
| Walk-in, showroom, site visit or exhibition | +10 |
| Any other source | +3 |
| Expected value 5 lakh or more / 1 lakh or more / any | +15 / +10 / +4 |
| Last contact within 3 days / 7 days | +15 / +8 |
| No contact for over 14 days / over 30 days | −10 / −20 |
| Follow-up date set / overdue / none | +5 / −10 / −5 |
| Salesperson's confidence | (confidence − 50) ÷ 5 |
| Priority Hot | +5 |
| Interested in more than one division | +5 |
| No phone number | −5 |

65 and over is Hot, 40 to 64 Warm, under 40 Cold.

The next step follows the same facts: call a lead nobody has spoken to, call now when the follow-up is overdue, send
the quotation once the requirement and budget are known, chase a quotation with no word for a week, book a showroom
or site visit, agree the final price and ask for the advance, or check in once and close it as lost.

## How Salesforce and Dynamics do it

- **Salesforce Einstein Lead Scoring** trains a model on the company's own converted and unconverted leads and shows
  a 1–99 score with the top positive and negative factors. It needs a few months of history and an extra licence.
- **Dynamics 365 Sales predictive lead scoring** also trains on past qualified and disqualified leads, grades leads
  A–D, and lists the reasons. It needs at least 40 qualified and 40 disqualified leads.
- **Both** also offer a "next best action" (Salesforce Einstein Next Best Action, Dynamics sales accelerator) driven by
  rules the admin sets.

MADIO's score is rules, not a trained model, for now: the reasons are plain, it works from day one, and it costs
nothing to run. Once there are a few hundred won and lost leads, the same reasons can feed a model that learns the
weights, as Salesforce and Dynamics do.
