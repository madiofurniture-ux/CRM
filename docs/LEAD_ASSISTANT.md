# Lead assistant

Leads → **Lead assistant** (`/leads/assistant`, `pages/LeadAssistant.jsx`): a chat that gathers a lead the way a colleague
would, and answers two quick questions. Type, or press the microphone and speak.

## What it does
- **Adds a lead.** Say "new lead", or just tell it about the customer in one go ("Customer name is Ravi Teja phone 98765
  43210 wants a bed, came through Instagram, budget 2 lakh"). It asks for whatever is still missing, one question at a
  time, with buttons for the likely answers: name, mobile number ("no number" marks it *check with manager*), source
  (the company's own Lead sources), reference (the referrer or campaign; "none" uses the source), then once: "anything
  else?" (what they want, budget, area, follow-up date). It then shows the lead and asks "Shall I create it?". Yes
  creates it, "change something" lets you correct any field in words ("phone is …", "budget 6 lakh"), "cancel" drops it.
- **Refuses a number that is already a lead**, without saying whose (that lead may be outside the asker's view).
- **Find a lead** ("find Ramesh", "find 98480 12345"): only among the leads the person's Role lets them see on the Leads
  screen (own / team / all, division limits, tenant).
- **My follow-ups today**: the person's own open tasks due today or overdue (tasks stay personal).
- **Help** lists these.

## How it works
- The browser turns voice into text (Web Speech API: Chrome, Edge, Android Chrome; English, Hindi, Telugu chosen under the
  chat; the microphone listens for one answer and sends it). A browser without it still works by typing.
- Each turn is `POST /assistant/chat` (`backend/lead_chat.py`, route in `server.py`): the message with the lead so far
  (`draft`), what was last asked (`asking`) and the chat's place (`stage`). The server keeps no conversation: the draft the
  screen sends back is checked again (a phone is ten digits starting 6-9, a division and source must be ours, a follow-up
  date is today or later), so it can't be used to slip in a bad value.
- **Reading what was said** (`backend/voice_lead.py`): plain rules always (mobile number, including spoken digit by
  digit and "double nine"; name; what they want; division by words; source; referrer; budget "5 lakh"; follow-up date
  "tomorrow", "on Friday"); Claude too when the company has set `ANTHROPIC_API_KEY` (same switch as the vendor-document
  reader), which reads Hindi, Telugu and free wording better. A short answer to the question just asked is read
  without calling Claude. The assistant's own wording is fixed text, so it never makes anything up, and Claude never
  decides what to do: it only reads the message.
- **It never saves.** When the person says yes, the reply says `create: true` and the screen makes the lead through the
  normal `POST /leads`, so every lead rule applies (name rules, duplicate phone, the follow-up task, division limits). The
  lead is assigned to the person who chatted, at stage New. If the Leads API refuses it, the chat says why and lets them fix it.
- `POST /voice/lead-draft` (text to a draft lead in one step) is kept for other callers; `GET /voice/status` says whether
  Claude is on.

## Privacy
In Chrome the browser's speech service is Google's. If Claude is on, the text of a message about a customer is sent to
Anthropic. The screen says both under the chat. With Claude off, nothing leaves our server beyond the browser's speech service.

## Not built
Transcribing an audio *file* (a WhatsApp voice note, a recorded call) needs a speech-to-text service and its key on the
server. Replies are in English. The assistant does not yet make quotations, tasks or other records: new abilities are new
intents in `lead_chat.classify` / the route.
