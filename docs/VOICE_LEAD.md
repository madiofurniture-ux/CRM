# Speak a lead

Leads → **Speak a lead** (`/leads/voice`, `pages/VoiceLead.jsx`): say a note about a customer, check the draft, save.

1. **Voice to text** happens in the browser (Web Speech API; Chrome, Edge and Android Chrome). English, Hindi and Telugu
   (`en-IN`, `hi-IN`, `te-IN`), chosen on the screen and remembered per browser. The words appear live in a box the
   person can fix, type into or paste into; a browser without speech support still works by typing. In Chrome the
   speech service is Google's: the screen says so.
2. **Text to a draft lead** (`POST /voice/lead-draft`, `backend/voice_lead.py`; needs the Leads *create* grant).
   - Always: plain rules read the note: a mobile number (digits, spaced, `+91`, or spoken word by word, "double nine"),
     name after "name is / customer / Mr", what they want (after "wants / looking for"), division by words (sofa →
     Furniture, paint / texture → MAP, door / window → D&W), source as the company's own Lead sources list spells it,
     who referred them, budget ("5 lakh", "50 thousand", "1 crore"), follow-up date ("tomorrow", "next week", "on
     Friday", "in 3 days", "20th November").
   - When the company has set `ANTHROPIC_API_KEY` (the same switch as the vendor-document reader), Claude reads the note
     first, so Hindi / Telugu and free wording work; whatever it leaves empty is filled from the rules. If it is off
     or fails, the rules answer alone. The screen says which one read the note, and that the text goes to Anthropic
     only when it is on.
   - Everything either reader returns is checked before it is shown: a phone is ten digits starting 6-9, a division is
     one of ours, a source is one on the list, a follow-up date is today or up to a year ahead, a budget is a sensible
     number. Nothing the Leads form would then refuse is offered.
3. **The person checks it.** Name, phone (or "check with manager"), source and reference are what a lead needs; missing
   ones are marked and *Create lead* waits. Area, division, requirement, budget and follow-up date are optional.
4. **Create lead** goes through the normal `POST /leads`, so every lead rule still applies (duplicate phone, name rules,
   the follow-up task made from the follow-up date, division limits). The lead is assigned to the person who spoke it, at
   stage New, and the transcript is kept in its remarks. The draft route saves nothing.

Not built: transcribing an audio *file* (a WhatsApp voice note, a recorded call). That needs a speech-to-text service
and its key on the server; today only live speech and typed or pasted text are read.
