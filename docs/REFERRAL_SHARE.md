# Referral share for the referring architect or interior designer

Some sales carry a share (often 10%) for the architect or interior designer who referred the customer. The share is
set on the quotation or the sales order, is worked out on the value **before GST**, and becomes that person's payout on
the Incentives page, where it moves Earned → Approved → Paid like any other incentive.

Code: `backend/referral_share.py` (rules), server.py "REFERRAL SHARE" (routes), the architect payout made in
`_provision_project_wallet_and_incentives`, `frontend/src/components/record/ReferralShareCard.jsx` (card on the
quotation and sales order pages), `frontend/src/pages/Incentives.jsx` (Referral shares tab).
Tests: `backend/tests/test_sales_flow_three_divisions.py`.

## Salesforce and Dynamics 365

- **Salesforce**: the partner who referred the deal is an Opportunity Partner (or Partner Account), and a referral fee %
  sits on the Opportunity behind field-level security, carried to the Order; payouts are usually a custom object or
  Salesforce Spiff / Incentive Compensation.
- **Dynamics 365 Sales**: the referrer is a Connection with the role Referral on the Opportunity, with a fee field on
  the Opportunity; partner payouts are handled in Finance as vendor payments or commission.

Both keep who referred the deal on the deal and hide the fee from people who shouldn't see margins. This follows them:
the referrer is the quotation's / order's Architect / Reference, the share lives in its own `referral_shares`
collection so ordinary quotation and order reads never carry it, and only people with the Incentives grant
(`commissions` view) can see it. Changing it needs Incentives edit, approve or create.

## What it does

- **Quotation page → Referral share**: pick who referred the customer and the %; the card shows the share on the value
  before GST. Convert to Sale makes the architect's payout at that rate (0% means no payout), instead of the default
  architect incentive (3% of the value with GST, or the commission rule's rate).
- **Sales order page → Referral share**: the share, what is due so far (the share of the money the customer has paid),
  paid out and payable now. Set, change or remove it here too, even after the order exists. A change re-prices the
  Earned payout; once the payout is Approved or Paid the share can't change from the card (409).
- **Incentives → Referral shares**: every architect payout with its order, rate, share, collected, due so far and
  payable now, with totals and an Approve button for Earned shares.
- **Architect page → OC payments** (the architect's own account): the same referral shares for that one architect,
  each with its order (link), customer, division, rate, base, share, what the customer has paid, due so far, payable
  now and paid date, beside the payments for work done for their firm. The Overview adds Due so far and Payable now
  tiles. People with Incentives approve can Approve an Earned share and Mark paid an Approved one there. Like
  Salesforce's Partner Account related list of referral fees, and Dynamics' payouts against the partner account.
- An order amendment re-prices an Earned referral payout on the new value before GST.

API: `GET/PUT /api/quotes/{id}/referral`, `GET/PUT /api/sales/{id}/referral` (`{pct, architect_id?}`, pct 0–30, empty
or 0 removes it), `GET /api/referral-payouts?status=&architect_id=`.

## Leads from an architect's portal link

A lead made from an architect's portal link (docs on the Architect portal) carries the share MADIO agreed with that
architect (`studio_referral_pct`). Converting that lead to a quotation starts the quotation's referral share at that
rate, with the architect as referrer, so the order's payout uses it without retyping. Staff with Incentives access can
still change it on the quotation or the order.
