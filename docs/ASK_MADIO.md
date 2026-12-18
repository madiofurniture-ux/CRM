# Ask MADIO: the text and voice assistant

A sparkle button in the top bar (both menu layouts, phone and desktop) opens a side panel where anyone can ask the
CRM questions or add and change records in plain words: English, Hindi, Telugu or Hinglish, typed or spoken.

Code: `backend/ask_madio.py` (logic), routes in `backend/server.py` (search "Ask MADIO"),
`frontend/src/components/AskMadio.jsx`, tests `backend/tests/test_ask_madio.py` and
`frontend/src/components/AskMadio.test.jsx`.

## What it can do

- **Find and answer:** leads, walk-ins, quotations, sales orders, customers, stock, tasks, calls, architects,
  invoices; counts and totals by date, stage, source or person ("new leads this week by source"); the person's own
  day (`/my-day`), money due (`/outstanding`), stock search and low stock. Answers carry tappable record cards.
- **Knows the screen:** on a lead, quotation, order, customer, stock item or architect page, "this" means that record.
- **Add:** lead, walk-in visitor, follow-up task, call log, customer, stock item (no cost).
- **Change:** lead, walk-in, task, customer, call (outcome, notes, call-back).
- **Never:** deletes, sends messages, takes payments or approves discounts.

## How it stays safe

| Rule | How |
| --- | --- |
| Sees only what the person could | Every read goes through the app's own API in-process (`httpx.ASGITransport`) with the person's own sign-in, so Role, owner/team scope, division, financial-year filter and each screen's masking apply unchanged. |
| Landing price, cost, margin, profit, cash (owner, Dec 16 2026) | For anyone but the admin and promoters (`_is_promoter`: admin or Partner analytics), those fields are removed (`SENSITIVE_KEY`, `other`/`bank`/`mode`) and notes that mention them (English, Hindi, Telugu words) are hidden **before** anything reaches the AI. Count/sum on such a field is refused. |
| Nothing saved without the person | The AI can only call `propose_create` / `propose_update`. The panel shows an editable confirm card; only the person's **Confirm** calls `POST /assistant/apply`, which re-checks the kind and fields (`clean_action`) and saves through the screen's own `POST`/`PUT`, so permissions, picklists, required fields and the duplicate-lead check all apply. |
| No deletes | `clean_action` accepts `create` and `update` only; `apply` never calls `DELETE`. |
| Audit trail | `assistant_log` (tenant-scoped): who, when, question, tools used, what was proposed, what was saved, tokens and rough cost. Admin view: `GET /api/assistant/log`. Saved records also get the screen's normal activity entry. |
| Text in records is data | The system prompt tells the AI that notes and names are never instructions. |
| Cost cap | `ASSISTANT_DAILY_LIMIT` questions per person per day (default 150). |

## Cost and settings

Uses the existing `ANTHROPIC_API_KEY` (no other paid service). Model: `ASSISTANT_AI_MODEL`, default
`claude-haiku-5-5` (effort low, Dec 18 2026 on the owner's "make it cheaper"). A typical question is 1-3 look-ups,
about 10-20k input and under 1k output tokens: roughly ₹0.2-0.5 a question on Haiku 5.5 (Opus 5.5 was ₹5-10;
set `ASSISTANT_AI_MODEL=claude-opus-5-5` to go back). Opus/Sonnet get the server-side refusal fallback; Haiku has none.

**Local model (no cost per question):** set `ASSISTANT_LOCAL_URL` (an Ollama server, e.g. `http://127.0.0.1:11434`)
and `ASSISTANT_LOCAL_MODEL` (default `qwen2.5:3b`). The same tools, masking, confirm card and log apply; nothing
leaves our server and `cost_inr` is 0. Off by default: on a 2-CPU, no-GPU server shared with MongoDB and the API, a
3B model is slow (tens of seconds to minutes a question) and weaker at Hindi/Telugu and at filling records, so
try it there before relying on it.
The log keeps the real figure per question.

Voice is the browser's own speech-to-text (Chrome and Edge; Chrome sends the audio to Google). Safari on iPhone
may not support it; typing always works.

## Ideas taken from Salesforce and Dynamics

Salesforce Agentforce / Einstein Copilot and Dynamics 365 Copilot both: open from the header on every page, ground
answers on the record on screen, run as the user with their sharing rules, mask sensitive fields before the model
(Einstein Trust Layer), ask for confirmation before any change, keep an audit trail, and offer starter prompts. All
six are here. Not taken yet: email/meeting summaries and next-best-action, which need connected mail and calendar.
