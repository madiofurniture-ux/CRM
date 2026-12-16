# AI-written follow-ups

**Write with AI** in the WhatsApp composer (lead, quotation and customer pages) drafts a follow-up message for the
salesperson to read, edit and send from their own WhatsApp. Nothing is ever sent by the CRM; what is sent is written
on the record's timeline as "AI draft", like any composer message.

- Pick what it is for (**Best for now**, follow-up, quotation nudge, site visit, thank you, payment reminder), the
  language (English, Hindi, Telugu, Hinglish) and the tone (friendly, formal, short).
- **Best for now** reads the record: a quotation opened in the last 3 days (offer a call), validity ending within
  3 days or passed, a link not opened after 2 days, a new enquiry nobody has followed up, no contact for 7+ days.
- `POST /api/whatsapp/ai-draft` `{record_type, record_id, purpose, tone, language}` returns
  `{text, method: "ai" | "rules", situation, why, ai_note}`; `GET /api/whatsapp/ai-status` says whether the AI key is
  set. Same access as the composer: the record opened with the caller's own rights and scope.

## What the AI may see

`backend/ai_followup.py` `context()` copies only what a customer may be told: first name, staff and company name,
division, stage, requirement, the quotation number, total, validity and link, whether the link was opened, and the
three newest notes. A note that mentions cash, landing / cost price, margin, discount, commission / OC, incentive,
bank or GST details is left out, and amounts are taken out of the rest. Landing prices and cash components are only
for the admin and the promoters, so they never reach the AI.

`check_ai_text()` throws a draft away when it mentions any amount other than the quotation's own total, or one of
those private words; the ready-made message for the situation is used instead.

The same holds in Hindi, Telugu and Hinglish (`PRIVATE_WORDS_IN`): a note that says नकद, లాండింగ్, nakad and the like,
or spells out an amount (हज़ार, లక్ష, lakh, thousand, rupees), is left out, and an AI draft that spells out an amount
(`MONEY_WORDS`) is refused, because a spelt-out amount can't be checked against the quotation's total.

## Without the AI

When `ANTHROPIC_API_KEY` is not set on the server, the AI fails, or its draft is refused, the composer gets a
ready-made English message chosen for the same situation (`by_rules()`), and says so under the message box.

## How Salesforce and Dynamics do it

| | Salesforce (Einstein Sales Emails) | Dynamics 365 (Copilot, Draft an email) | MADIO |
|---|---|---|---|
| Grounding | Opportunity, contact and recent activity | Opportunity / lead record and email thread | Lead / quotation / customer, notes, quotation views |
| Choices | Purpose (follow up, propose a meeting…) | Purpose, tone (formal, friendly), length | Purpose, tone, language (English, Hindi, Telugu, Hinglish) |
| Sending | Rep reviews and sends | Rep reviews and sends | Rep reviews and sends on WhatsApp |
| Guardrails | Einstein Trust Layer (data masking) | Responsible AI filters | Private fields never sent; amount check on the draft |

Tests: `backend/tests/test_ai_followup.py`, `frontend/src/components/WhatsAppComposer.test.jsx`.
