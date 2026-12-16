# Architect portal

Asked by Jags on 16 Dec 2026: architects and interior designers browse MADIO's kits and combos, download product
pictures for their project renders, and share a kit with their client; when that client buys, the referral share is
credited to that architect. Partner pages show selling prices before GST only, never landing prices, margin or the
supplier.

Code: `backend/studio_portal.py` (rules and the whitelist of what an outsider sees), server.py "Architect portal"
(routes), `frontend/src/pages/StudioPortal.jsx` (`/sp/:token` for the architect, `/sc/:token` for the client), the
**Share kits with an architect** panel on Architect Studio → Furniture kits (`StudioKits.jsx`). Tests:
`backend/tests/test_studio_portal.py`.

## How the big CRMs do it

- **Salesforce**: Experience Cloud partner portal; partners see shared catalogues and register deals, and the partner
  account is carried on the opportunity.
- **Dynamics 365**: Power Pages partner site; the referrer is a Connection with the role Referral on the opportunity.

Here an architect has no staff login (none exists for outsiders, docs/ARCHITECT_STUDIO.md): the link is the sign-in.
It is made for one architect record, expires and can be switched off, the same way catalogue links work. The lead a
client makes carries the architect as its Reference, which is what the quotation and the referral share use.

## What each person can do

| who | what |
|---|---|
| Staff with **Architects view** | see the links made, how often each was opened, pictures downloaded, client links and enquiries |
| Staff with **Architects edit** | make a link for an architect (their share %, default 10, up to 30; days, default 90, up to 365), switch one off |
| The architect (`/sp/…`) | every **Published** kit with its price before GST and band; open a kit, swap pieces (price shown for each swap), download each product's pictures full size, download the kit PDF with prices, make a link for a client for that kit with their swaps |
| The client (`/sc/…`) | that kit with the architect's choices and its price, the kit PDF, **Ask for a quotation** (name, mobile, note) |

- A client link lives only as long as the architect's link: switching the architect's link off, or its expiry, stops
  the client links made from it. An architect link makes at most 300 client links.
- **Ask for a quotation** makes one lead per client link: Source *Architect*, Reference = the architect (linked,
  `reference_type: architect`, `architect_id`), Furniture, handled by the staff member who made the architect's link,
  with the kit and the client's note in Remarks, and `studio_referral_pct` = the architect's share. Asking again adds a
  note to that lead. A number that already has an open lead gets a note on that lead instead of a second lead.
- The client never sees the architect's share.

## What an outsider never sees

Every reply is built from a whitelist (`studio_portal.public_kit`, `public_card`, `kit_summary`): kit name, code,
flat type, range, description, pieces, product name, category, size, unit, selling price, small picture, picture
count, price card rows (selling prices), band and swap price effects. Landing cost, margin, discount rules, vendor,
supplier codes and draft kits are never read into these replies. Pictures are served only for products in a
Published kit and only when the stored bytes are a real JPEG, PNG or WebP.

## Referral share

The share % on the link is what MADIO agreed with that architect. The lead carries it (`studio_referral_pct`) and the
architect as Reference. The referral share on the quotation or sales order (docs/REFERRAL_SHARE.md, PR 165) is what
makes the payout: set it on the quotation from the lead (the architect is already the Reference). Making that share
fill itself from the lead is the next step once PR 165 is live.

## Still to come

- The architect's own list of their clients and enquiries on their page.
- Kits chosen per architect (today every Published kit is shown).
- A login for architects (user accounts for outsiders) if links are not enough.
