// Guidance for the team (docs/GUIDANCE.md): the Start here task cards, the Help panel's steps for each screen, and the
// "Show me" walkthroughs that point at the real buttons. Plain, short English; one action per step.
//
// PATHS     "Your first week" for each kind of person (sales, manager, accounts, reception, store, admin, staff):
//           the TASKS to learn, in order, in stages. `guideRole` picks the path from what the person can open.
// TASKS     what someone wants to get done, in the order a sales day runs. `perm` is the page grant it needs
//           (canAccess); `tour` names a walkthrough in TOURS.
// SCREENS   matched to the current address (first match wins; `match` is a path prefix, `exact` for "/").
// TOURS     steps: `to` (open this screen first), `target` (a CSS selector on the real screen), `text`, and
//           `waitClick` (the person taps the highlighted button to go on, e.g. one that opens a form).
// A task may also carry `adminOnly` (setup jobs) or `grant` (a Role module needed on top of `perm`, for pages open to all).
// `act` [module, action] is an action the job needs on top of opening the page (e.g. leads create for Make lead).

const ADD = '[data-testid="topbar-add-btn"]';

export const TASKS = [
  {
    id: "walkin", title: "A customer walked in", blurb: "Write down every visitor, even if they only look around.",
    perm: "visitors", to: "/visitors", tour: "walkin",
    steps: [
      "Open Visitors.",
      "Tap “Log Visitor”.",
      "Type their mobile number first. If they came before, the CRM shows them: use that.",
      "Fill in name, area, what they are looking for and who referred them (architect).",
      "Under “Interested in”, tap every division they want: MAP, Furniture, Doors & Windows (one or more).",
      "Ready to quote now? Tap “Save & make lead”: the walk-in is saved and its lead opens, ready for a quotation.",
      "Only looking today? Tap Save. You can tap “Make lead” on their row later.",
    ],
  },
  {
    id: "walkin-lead", title: "Turn a walk-in into a lead", blurb: "One tap from the showroom floor to a lead, then a quotation.",
    perm: "visitors", grant: ["leads"], act: ["leads", "create"], to: "/visitors", tour: "walkin-lead",
    steps: [
      "Open Visitors.",
      "Find the walk-in (search by name or phone number, typed any way).",
      "In the “Lead & quotations” column, tap “Make lead”. If the customer already has an open lead, the walk-in joins it instead of making a second one.",
      "The column now shows the lead and every quotation made on it. Tap one to open it.",
      "“No quotation yet → open lead” takes you to the lead, where you make the quotation.",
    ],
  },
  {
    id: "lead", title: "Add a new lead", blurb: "Someone called, messaged or was referred: put them in.",
    perm: "leads", to: "/leads", tour: "lead",
    steps: [
      "Open Leads.",
      "Tap “Quick add”.",
      "Type name and mobile number. If this customer already has an open lead in the same division, the CRM shows it.",
      "Same enquiry? Open that lead and add to it. A new requirement (another room, another site) is a new lead: tap “Save as a new enquiry”.",
      "Choose where they came from (source) and the division.",
      "Set a follow-up date, so the CRM reminds you.",
      "Tap Save.",
    ],
  },
  {
    id: "storewalk", title: "Quote while walking the showroom", blurb: "On the phone: add products as the customer points at them.",
    perm: "quotes", to: "/quotes/walk", tour: "storewalk",
    steps: [
      "Open Store Walk Quote.",
      "Link the customer first (search by name or phone, or add them).",
      "Search or scan each product the customer likes; tap it to add. Pick the room it is for.",
      "Something not in the list? Use “Add it by hand”.",
      "Tap “Make quotation”. Share the PDF on WhatsApp straight away.",
    ],
  },
  {
    id: "quote", title: "Make a quotation at the desk", blurb: "A full quotation with prices, discount and terms.",
    perm: "quotes", to: "/quotes", tour: "quote",
    steps: [
      "Open Deals / Quotes.",
      "Tap “New Quotation”.",
      "Pick the customer (link them: the quotation then shows on their card).",
      "Add the products: pick from stock or the catalogue, or type them in.",
      "Doors & Windows: pick the Typology for each line — its diagram and description fill in; Category narrows a long list first.",
      "Each line shows what kind it is: a stock item (“Only 2 free · lower by 1” in red when there isn't enough: lower the quantity, or add the extra pieces as a line typed by hand so they are ordered), or “Available option” for MAP finishes and Doors & Windows openings, which are made for the order and are never counted as stock.",
      "A row not wanted? Tap its bin icon to remove it (anyone who can make or edit quotations can). It shows on the quotation's Activity.",
      "Check the discount, GST and total at the bottom.",
      "Tap “Save Quotation”, then open the PDF to send it.",
    ],
  },
  {
    id: "convert", title: "The customer said yes: make the order", blurb: "Convert the quotation to a sale. Vendor purchase orders are drafted for you.",
    perm: "quotes", to: "/quotes",
    steps: [
      "Open the quotation. A lead with several quotations counts only its Primary one in the pipeline; to change it, open the other quotation and tap “Make primary”.",
      "Tap “Convert to sale”. Don't see it? Ask an admin or the Sales Manager: converting needs that access.",
      "The order is made once, even if two people tap at the same time.",
      "From now on the quotation's lines and prices are locked. Any change is made on the order.",
      "Lines bought from a vendor (made to order, MAP, Doors & Windows) get a Draft purchase order for each vendor by themselves. Stock lines are held for the customer.",
      "Purchase checks each Draft PO under Purchase Orders and issues it. A PO over ₹1,00,000 needs approval first.",
    ],
  },
  {
    id: "followups", title: "Do today's follow-ups", blurb: "Call everyone who is due today or overdue — the same list also shows as a panel on Daily Planner.",
    perm: "leads", to: "/follow-ups", tour: "followups",
    steps: [
      "Open Lead Follow-ups (or the Follow-ups tab on Daily Planner).",
      "Start with “Overdue” (red), then “Today”.",
      "Call the customer. Then write the next action, or move the follow-up date (Tomorrow, 3 days, 1 week).",
      "When a lead is lost or won, change its stage on the lead.",
    ],
  },
  {
    id: "call", title: "Write down a phone call", blurb: "Every call in or out, so nothing is forgotten.",
    perm: "calls", to: "/calls", tour: "call",
    steps: [
      "Open Leads, then Call Log on the strip under the title.",
      "Type the phone number. If the person is in the CRM, their name comes up.",
      "Tap what happened (answered, no answer, call back…).",
      "Add a short note and tap Save.",
    ],
  },
  {
    id: "checkin", title: "Check in when you arrive", blurb: "Your attendance, from your phone at the showroom.",
    perm: "attendance", to: "/attendance", tour: "checkin",
    steps: [
      "Open Attendance.",
      "Allow location when the phone asks.",
      "When it says you are inside the showroom area, tap “Punch Check-In”.",
      "Before you leave, come back and tap “Punch Check-Out”.",
      "Need a day off? Use the Leave tab.",
    ],
  },
  {
    id: "task", title: "Plan my work", blurb: "Things to do, with a time and a reminder. Daily Planner is now the one screen for this — its own tabs also hold Tasks, Meetings, Follow-ups and (for managers) the team's day.",
    perm: "tasks", to: "/daily-planner", tour: "task",
    steps: [
      "Open Daily Planner.",
      "Type it into “Quick-add a task” and press Enter — or tap an hour below to plan it at that time.",
      "Need the full list, filters or an existing task's details? Use the Tasks tab above the planner.",
      "Give it a time to get a reminder pop-up on any screen.",
    ],
  },
  {
    id: "customer", title: "Find a customer and everything about them", blurb: "Quotes, orders, payments, visits: on one page.",
    perm: "customers", to: "/customers",
    steps: [
      "Use the search box at the top of any screen: type a name or phone number. Type the number any way: “+91 85199 81203”, “85199 81203” or “8519981203” all find the same person.",
      "Tap the customer. Their page shows visits, quotations, orders, payments and projects.",
      "From there you can make a quotation or add a note.",
      "Saved as a customer but really an architect or designer? Tap “Change to architect” on their page. Their earlier leads, quotations and sales stay linked, and the change is written on their timelines.",
      "Many architects saved as customers? On the Customers or Contacts list, tick them and tap “Change to architect” once. You see who was changed, skipped or failed.",
    ],
  },
  {
    id: "catalogue", title: "Share a catalogue or price list", blurb: "Send a link on WhatsApp; it always shows the latest version.",
    perm: "quotes", grant: "documents", to: "/catalogues",
    steps: [
      "Open Catalogues.",
      "Find the brochure or price list.",
      "Tap Share, then copy the link or send it on WhatsApp.",
    ],
  },
  {
    id: "payment", title: "Record a customer payment", blurb: "Money received against an order or invoice.",
    perm: "finance-payments", grant: ["invoice-gen"], to: "/payments",
    steps: [
      "Open Payments & Tax Invoices.",
      "Tap “Record Payment”.",
      "Pick the customer and the order or invoice it is for.",
      "Enter amount, date and mode (cash, UPI, bank). Add the reference number.",
      "Tap Save. The balance due updates by itself.",
    ],
  },
  {
    id: "vendor-invoice", title: "Check a vendor's invoice against the PO", blurb: "Upload the invoice; the CRM shows what differs.",
    perm: "purchase-orders", to: "/purchase-orders",
    steps: [
      "Open Purchase Orders and tap the PO.",
      "Tap “Attach invoice” and choose the vendor's invoice (PDF, Excel or a photo).",
      "Look at the rows marked “Different”, “Not on invoice” or “Not on PO”.",
      "Tick only the changes the PO should take, then tap “Attach invoice to PO”.",
    ],
  },
  {
    id: "approve", title: "Approve or reject a request", blurb: "When someone sends you a quotation, order or lead for sign-off.",
    perm: "approvals", to: "/items-to-approve", tour: "approve",
    steps: [
      "Open Items to Approve (under People, or the Approval bar on the record itself).",
      "“Waiting for me” lists what needs your decision. Open one to see who sent it and why.",
      "Look at the record (tap its name). A yellow note means it was edited after it was sent.",
      "Tap Approve, or write the reason and tap Reject (a reason is needed to reject).",
      "It moves to the next person, or finishes and does what the company set up (for example, moves the stage).",
    ],
  },
  {
    id: "send-approval", title: "Send something for approval", blurb: "Big discount, large order: get a sign-off before it goes out.",
    perm: "quotes", to: "/quotes",
    steps: [
      "Open the lead, quotation or purchase order.",
      "Find the Approval bar and tap “Send for approval” (it shows only when a process fits this record).",
      "Add a note for the approvers if it helps, then tap Send.",
      "Follow it under Items to Approve → “I sent”. Sent by mistake? Tap “Take it back” while it is waiting.",
    ],
  },
  {
    id: "team-day", title: "See and plan the team's day", blurb: "Who is doing what, hour by hour. Move work by dragging it.",
    perm: "tasks", to: "/work-schedule",
    steps: [
      "Open Work Scheduler.",
      "Pick a day, or tap Week for Monday to Sunday.",
      "Drag a task to another person or hour to move it. Tap an empty hour to give someone a task.",
      "“Still open from earlier days” lists unfinished work to plan again.",
    ],
  },
  {
    id: "sales-tracker", title: "See how the team is selling", blurb: "Targets, deals, lost reasons and what is going cold, by division.",
    perm: "analytics", to: "/sales-tracker",
    steps: [
      "Open Sales Tracker (Insights).",
      "Pick the division and the period.",
      "Look at deals by stage and the reasons deals were lost.",
      "For deals going quiet, open Lead Follow-ups → Going cold, and ask the owner to call.",
    ],
  },
  {
    id: "accounts-desk", title: "Start the day at the Accounts Desk", blurb: "What is due, what came in and what is waiting for you.",
    perm: "invoice-gen", to: "/accounts",
    steps: [
      "Open Accounts Desk.",
      "Check “Waiting on you” first: money requests to approve and invoices to issue.",
      "Then payments due and overdue balances.",
      "Tap any line to open it.",
    ],
  },
  {
    id: "money-request", title: "Ask for money, or pay a request", blurb: "Expenses and advances, paid out of a Cashbook wallet.",
    perm: "expenses", to: "/money-requests",
    steps: [
      "Open Money Requests.",
      "Tap New request: what it is for, the amount and who should approve.",
      "The approver approves it; accounts pay it from a wallet and it shows in the Cashbook.",
    ],
  },
  {
    id: "goods-in", title: "Receive goods from a vendor", blurb: "From “expected” to “in stock”, step by step.",
    perm: "inventory", to: "/goods-receipts",
    steps: [
      "Open Goods Receipts.",
      "When the goods come, tap “Goods arrived”.",
      "Count them and look for damage, then tap “Checked” and write down anything wrong.",
      "Tap “Receive goods” to put each item into stock.",
    ],
  },
  {
    id: "stock-count", title: "Count the stock", blurb: "Check the shelves against the CRM. Someone else approves the result.",
    perm: "inventory", to: "/stock-counts",
    steps: [
      "Open Stock Counts and tap “New count”: pick a floor or a category.",
      "Walk the floor and type how many you find of each item.",
      "Tap “Send for approval”. The approver checks the differences.",
    ],
  },
  {
    id: "delivery", title: "Send goods to a customer", blurb: "A delivery challan: what went out, in which vehicle, who received it.",
    perm: "sales", to: "/delivery-challans",
    steps: [
      "Open Delivery Challans and start one against the customer's order.",
      "Enter how many of each item goes out (partial deliveries are fine).",
      "Tap Dispatched: add the vehicle and driver. Share the link on WhatsApp.",
      "When it arrives, tap Delivered and add who received it and a photo of the signed copy.",
    ],
  },
  {
    id: "roles", adminOnly: true, title: "Give people the right access", blurb: "Every person needs a Role; the Role decides what they can open and do.",
    perm: "roles", to: "/admin/roles",
    steps: [
      "Open Role Manager.",
      "For each Role, tick what it may view, create, edit, delete, approve or export.",
      "Set the reach: own records, the team's, or all. Limit a Role to one or more divisions if needed.",
      "Give each person their Role on their card. No Role means no access.",
      "“Works in every division (all teams)” on a person's card lets them work in Furniture, MAP and Doors & Windows and see the whole company as their team, whatever their Role says. Everyone has it from 7 Dec 2026; new people start with it. Untick it to keep someone to their Role's divisions and team.",
    ],
  },
  {
    id: "staff-import", adminOnly: true, title: "Load staff from the Employee Data sheet", blurb: "Details, Roles and logins for everyone in one go.",
    perm: "staff-import", to: "/admin/staff-import",
    steps: [
      "Open Staff import and choose the Employee Data sheet.",
      "Check the preview: who matches an account, which Role each designation gets, who needs a login.",
      "Tick what to save, then tap Save. Copy the one-time passwords and hand them out privately.",
    ],
  },
  {
    id: "data-check", adminOnly: true, title: "Check the data is connected", blurb: "Leads, walk-ins and architects tied to the right customers.",
    perm: "data-check", to: "/admin/data-check",
    steps: [
      "Open Data check.",
      "Read what it found; it only fills links that are empty and certain.",
      "Tap Fix to apply, and run it again after any big data load.",
    ],
  },
  {
    id: "approval-process", adminOnly: true, title: "Set up an approval", blurb: "“A quotation over ₹5,00,000 needs the sales manager, then you.”",
    perm: "flows", to: "/admin/flows",
    steps: [
      "Open Flows and choose the Approval processes tab.",
      "Tap “New approval process”: name it and choose what it approves (quotation, order, lead…).",
      "Add the entry conditions (for example Total ≥ 500000) and the approval steps, in order.",
      "Choose what happens when it is approved (for example move to a stage) and when it is rejected.",
      "Switch it on. People then see “Send for approval” on those records.",
    ],
  },
  {
    id: "flow", adminOnly: true, title: "Automate a repeated job", blurb: "When something happens, do the follow-up automatically.",
    perm: "flows", to: "/admin/flows",
    steps: [
      "Open Flows and tap “New flow”, or start from one of the examples.",
      "Choose when it runs (a record is created, changes stage, a date comes up…) and any conditions.",
      "Add steps: create a task, alert someone, set a field, move the stage, update the customer, take turns assigning, or a Decision (if / else).",
      "Use “Test on a record” to see what it would do, then switch it on. The Run log shows what happened.",
    ],
  },
];

export const SCREENS = [
  { match: "/start", title: "Start here",
    what: "The tasks you do most, each with simple steps and a “Show me” button.",
    steps: ["Tap a task to see its steps.", "“Show me” opens the right screen and points at each button.",
            "The ? Help button on every screen explains that screen."] },
  { match: "/", exact: true, title: "Dashboard",
    what: "Today at a glance: visitors, leads, quotations and what needs your attention.",
    steps: ["Tap any number to open the list behind it.", "Use the menu on the left (or the bottom bar on a phone) to go to a screen.",
            "Not sure where to start? Open “Start here” from the menu."] },
  { match: "/visitors", title: "Visitors", task: "walkin",
    tips: ["Type the phone number first: it finds a customer who came before, so you don't make a second card.",
           "Write who referred them (the architect). This is how architects' referrals are counted.",
           "Log every walk-in, even if they only look around.",
           "“Lead & quotations” shows each walk-in's lead and quotations. Tap “Make lead” where there is none yet.",
           "On the form, “Save & make lead” saves the walk-in and opens its lead in one go."] },
  { match: "/leads", title: "Leads", task: "lead",
    tips: ["Always set a follow-up date. Leads without one are listed as “No follow-up date” in Follow-ups.",
           "Use the column filters to find your own leads quickly.", "Open a lead to change its stage, add a note or make a quotation.",
           "One customer can have several leads, one for each enquiry. The lead page lists the customer's other leads."] },
  { match: "/follow-ups", title: "Lead Follow-ups", task: "followups",
    tips: ["Red (Overdue) first, then Today.", "After every call, write the next action or move the date: an empty next action shows up here again."] },
  { match: "/quotes/walk", title: "Store Walk Quote", task: "storewalk",
    tips: ["Link the customer before you start adding products.", "“In our store” is stock on the floor; “Vendor catalogues” are items made to order.",
           "A red label like “Only 1 free · lower by 1” means there isn't enough in stock: lower the quantity, or add the rest by hand so it is ordered from the vendor."] },
  { match: "/quotes/ws", title: "Quotation", task: "quote",
    tips: ["Check the total and discount at the bottom before sending.", "Open the PDF to see exactly what the customer will get.",
           "“Prepared by” can be anyone in the company, from any division: pick them from the list.",
           "Remove a row with its bin icon; the Activity tab records who removed it. Once the quotation is an order, its rows are locked.",
           "“Available option” on a MAP or Doors & Windows line means it is made for the order, not taken from stock."] },
  { match: "/quotes/followups", title: "Quote Follow-ups",
    what: "Quotations sent and not yet answered.",
    steps: ["Call the customer about each quotation.", "Mark it won or lost, or set the next follow-up date."] },
  { match: "/quotes", title: "Deals / Quotes", task: "quote",
    tips: ["A quotation linked to the customer shows on their page. Every quotation belongs to a lead.",
           "Once the customer says yes, open the quotation and tap “Convert to sale”. Its lines are then locked.",
           "A lead with more than one quotation counts only the Primary one in the pipeline. “Make primary” on the quotation changes it.",
           "To hand a quotation to someone else, open it and tap “Change owner” (Prepared by).",
           "Each stock item shows what is in stock. Red “Only … free” means not enough: lower the quantity, or add the rest as a line typed by hand so it is ordered."] },
  { match: "/calls", title: "Call Log", task: "call",
    tips: ["Write down calls you missed too (“No answer”): the CRM can remind you to call back."] },
  { match: "/attendance", title: "Attendance", task: "checkin",
    tips: ["Checked in at the wrong place? Ask your manager to correct it.", "The calendar shows your month: P present, L late, HD half day, A absent."] },
  { match: "/tasks", title: "Tasks", task: "task",
    tips: ["Give the task a time to get a reminder pop-up."] },
  { match: "/daily-planner", title: "Daily Planner",
    what: "Your whole day hour by hour: your tasks and lead follow-ups, meetings, quotations to follow up, goods to receive and deliveries to make.",
    steps: ["Use the arrows to move between days.", "Quick add puts a task on the day you are looking at.",
      "Tap an hour (the + sign) to add a task at that time; it reminds you 15 minutes before.",
      "Tap the circle to tick a task done; tap the task to move it to another time or day."],
    tips: ["“Still open from earlier days” lists what you didn't finish: tap “Plan for today”.",
      "Goods in / Delivery cards open the Goods Receipts or Delivery Challans screen for that job."] },
  { match: "/goods-receipts", title: "Goods Receipts",
    what: "What the store is waiting for. Every issued purchase order is expected here and goes step by step: Expected, Arrived, Checked, Received.",
    steps: ["When the goods come, tap “Goods arrived”.", "Count them and look for damage, then tap “Checked” (write down anything wrong).",
      "Tap “Receive goods” to put them into stock."],
    tips: ["Each step puts a task on the store person's day, and ticks it off when the next step is done.",
      "“Change” gives the job to someone else or moves the expected date; their task moves too."] },
  { match: "/materials", title: "MAP Materials",
    what: "MAP's paints, textures and tools: what is in stock, the partner's invoices the accounts team loaded, and what each project used. The cost of what a project used goes into its P&L.",
    steps: ["Tap “Load vendor invoice” and pick the partner's PDF. Check each line (batch, quantity, unit, the item it goes into), then tap “Add to stock”.",
      "When material goes to a site, tap “Record material used”, pick the project and the items.",
      "Unused material back from the site: open the project and tap “Bring back” on that line."],
    tips: ["The same invoice can't be loaded twice. A wrong one can be undone while its material is still on the shelf.",
      "Costs are before GST, at the average landing price of what is on the shelf."] },
  { match: "/stock-counts", title: "Stock Counts",
    what: "Count what is on the shelves and compare it with the CRM. The stock is corrected only after someone else approves the count.",
    steps: ["Tap “New count” and pick a floor or a category (or leave both empty for all stock).",
      "Walk the floor and type how many you find of each item. Each number is saved when you leave the box.",
      "Found something that isn't on the list? Add it with “Add an item found”.",
      "When you're done, tap “Send for approval”. The approver checks the differences and approves or rejects."],
    tips: ["The CRM remembers its own number at the moment you count, so sales made later are never undone.",
      "Approving posts only the differences, as Adjustments on the Stock Ledger.",
      "The person who counted can't approve their own count."] },
  { match: "/stock-transfers", title: "Stock Transfers",
    what: "Move stock between your sites, such as the Kondapur showroom and the Bollaram godown. The company's total never changes; only where the pieces are.",
    steps: ["Tap “New transfer”, pick where the stock leaves from and where it goes, and add the items with how many.",
      "When the pieces leave, open the transfer and tap “Send now”. They show as on the way.",
      "When they arrive, tap “Mark received”. They now count at the new site."],
    tips: ["The main site holds every piece not recorded at another site, so sales and goods received work as before.",
      "Each step is written on the Stock Ledger, so you can see who sent and who received.",
      "An admin adds or renames sites with “Edit sites”."] },
  { match: "/work-schedule", title: "Work Scheduler",
    what: "Everyone's day hour by hour: who is doing what, and when. Admins and team managers see their people; everyone else sees their own day.",
    steps: ["Use the arrows or the date to pick a day. “Week” shows Monday to Sunday for everyone.",
      "Drag a task to another person or hour (or, in Week, another day) to move it.",
      "Tap an empty hour (the + sign) to give someone a task at that time.", "Tap a task to change it or tick it done."],
    tips: ["“Still open from earlier days” lists unfinished work: drag it onto today or tap “Plan for today”.",
      "A task given a time pops up for the person 15 minutes before.", "On a phone, “By person” shows each person's day as a list.",
      "“Goods in & out” shows deliveries coming from vendors and going to customers, with who is handling them."] },
  { match: "/customers", title: "Customers", task: "customer",
    tips: ["Search by phone number: it's the surest way to find the right person. Spaces and +91 don't matter.",
      "“Change to architect” on a customer's page fixes an architect who was saved as a customer. Nothing is lost: their deals stay linked.",
      "Several at once: tick the customers in the list, then tap “Change to architect” in the bar that appears."] },
  { match: "/architects", title: "Architects",
    tips: ["Search by name, firm, area or phone number (with or without +91 and spaces).",
      "An architect saved as a customer by mistake? Open the customer and tap “Change to architect”."] },
  { match: "/contacts", title: "Contacts",
    tips: ["One card per person. Search by name, company, email or phone number, typed any way.",
      "Fix a name, number or email on the card: it changes on their customer and architect records too.",
      "A customer who is really an architect: open their card and tap “Change to architect”.",
      "Many of them: tick the customers in the list (filter by Customer first), then tap “Change to architect” once."] },
  { match: "/catalogues", title: "Catalogues", task: "catalogue" },
  { match: "/virtual-catalogue", title: "Virtual Catalogue",
    what: "Products our vendors make to order, with MADIO prices.",
    steps: ["Search or filter to find a product.", "Tap it to see pictures, sizes and price.", "Add it to a lead's shortlist or straight to a quotation."] },
  { match: "/payments", title: "Payments & Tax Invoices", task: "payment" },
  { match: "/purchase-orders", title: "Purchase Orders", task: "vendor-invoice",
    tips: ["When a quotation becomes an order, the lines bought from vendors arrive here as one Draft PO for each vendor. Check the rates, then issue it.",
           "Each order's lines are put on a PO only once, even if the order is saved again.",
           "“Read vendor document” turns a vendor's quotation or proforma into a new PO.",
           "“Attach invoice” checks the vendor's invoice against a PO you already have."] },
  { match: "/items-to-approve", title: "Items to Approve", task: "approve",
    tips: ["Sent something by mistake? Under “I sent”, tap “Take it back” while it is still waiting.",
           "“All” shows everything you were part of; an administrator sees the whole company.",
           "Each request you are asked to decide also shows as a task on your Daily Planner."] },
  { match: "/admin/flows", title: "Flows",
    what: "Automations and approvals your company builds itself: when something happens, do the follow-up for you.",
    steps: ["Flows tab: tap “New flow”, or start from an example.", "Approval processes tab: build a sign-off chain for quotations, orders, leads…",
            "Run log tab: what each flow did, step by step."],
    tips: ["Use “Test on a record” before you switch a flow on.", "A flow that messages customers asks you to confirm before it goes live."] },
  { match: "/admin/roles", title: "Users & access", task: "roles" },
  { match: "/admin/staff-import", title: "Staff import", task: "staff-import" },
  { match: "/admin/data-check", title: "Data check", task: "data-check" },
  { match: "/sales-tracker", title: "Sales Tracker", task: "sales-tracker" },
  { match: "/money-requests", title: "Money Requests", task: "money-request" },
  { match: "/accounts", title: "Accounts Desk", task: "accounts-desk" },
  { match: "/delivery-challans", title: "Delivery Challans", task: "delivery" },
  { match: "/sales", title: "Sales Register",
    what: "Orders the customers confirmed.",
    steps: ["Open an order to see its items, payments and delivery.", "Use Delivery Challans when goods go out."],
    tips: ["Lines bought from a vendor get their Draft purchase order automatically when the order is made.",
           "Stock lines are held for this customer until the invoice is issued."] },
];

export const TOURS = {
  walkin: [
    { to: "/visitors", target: ADD, text: "When a customer walks in, tap “Log Visitor”.", waitClick: true },
    { target: '[data-testid="vf-phone"]', text: "Type their mobile number first. If they visited before, the CRM finds them." },
    { target: '[data-testid="visitor-save"]', text: "Fill in name, area and what they need, then tap Save." },
  ],
  "walkin-lead": [
    { to: "/visitors", target: '[data-testid^="visitor-convert-"], [data-testid^="visitor-lead-"]', text: "The “Lead & quotations” column: “Make lead” turns a walk-in into a lead; once made, its lead and quotations show here." },
    { target: ADD, text: "For a new walk-in, tap “Log Visitor”.", waitClick: true },
    { target: '[data-testid="visitor-save-lead"]', text: "Fill it in, then tap “Save & make lead”: the lead opens, ready for a quotation." },
  ],
  lead: [
    { to: "/leads", target: '[data-testid="leads-quick-add"]', text: "Tap “Quick add” to put in a new lead.", waitClick: true },
    { target: '[data-testid="form-save"]', text: "Type name and phone, choose the source, set a follow-up date, then tap Save." },
  ],
  storewalk: [
    { to: "/quotes/walk", target: '[data-testid="walk-customer"]', text: "First link the customer: search by name or phone, or add them." },
    { target: '[data-testid="walk-search"]', text: "Search for each product the customer likes and tap it to add it." },
    { target: '[data-testid="walk-manual"]', text: "Not in the list? Add it by hand here." },
    { target: '[data-testid="walk-basket-bar"]', text: "Everything chosen is here. Tap “Make quotation” to finish and share the PDF." },
  ],
  quote: [
    { to: "/quotes", target: ADD, text: "Tap “New Quotation”.", waitClick: true },
    { target: '[data-testid="quote-form-gallery"]', text: "Add products from the picture gallery, or type them in the lines below. A row not wanted? Tap its bin icon." },
    { target: '[data-testid="quote-form-subtotal"]', text: "Check the total here." },
    { target: '[data-testid="quote-save"]', text: "Tap “Save Quotation”. Then open its PDF to send it." },
  ],
  followups: [
    { to: "/follow-ups", target: '[data-testid="bucket-overdue"]', text: "Start with Overdue: these customers were due a call already." },
    { target: '[data-testid="bucket-today"]', text: "Then everyone due today." },
    { target: '[data-testid="followups-page"]', text: "After each call, write the next action or move the date with the buttons on the lead." },
  ],
  call: [
    { to: "/calls", target: '[data-testid="call-phone"]', text: "Type the phone number. A customer already in the CRM is found." },
    { target: '[data-testid="call-outcomes"]', text: "Tap what happened on the call." },
    { target: '[data-testid="call-save"]', text: "Add a short note and tap Save." },
  ],
  checkin: [
    { to: "/attendance", target: '[data-testid="geofence-verdict"]', text: "This shows whether you are inside the showroom area. Allow location if the phone asks." },
    { target: '[data-testid="att-checkin"]', text: "Tap “Punch Check-In” when you arrive. Come back to check out before you leave." },
  ],
  approve: [
    { to: "/items-to-approve", target: '[data-testid="approvals-tab-waiting"]', text: "Requests waiting for your decision are here. Open one to see who sent it and why." },
    { target: '[data-testid="approvals-tab-submitted"]', text: "What you sent for approval is here: follow it, or take it back while it is waiting." },
    { target: '[data-testid="approvals-page"]', text: "Each request shows its history. Approve it, or write the reason and reject it." },
  ],
  task: [
    { to: "/tasks", target: ADD, text: "Tap “New Task”.", waitClick: true },
    { target: '[data-testid="task-title"]', text: "Write what needs doing." },
    { target: '[data-testid="task-save"]', text: "Pick the date, time and reminder, then tap Save." },
  ],
};

/** How the screen is laid out, for the "Find your way around" card on Start here. */
export const LAYOUT = [
  ["Top left: the nine dots", "App Launcher. Tap it to switch between Sales, Finance, Delivery, Stock, People, Insights and Setup."],
  ["Along the top: tabs", "The screens of the app you are in. On a phone, slide the tabs sideways."],
  ["Under a screen's title: the strip", "More screens for the same job. Leads has Follow-ups and Call Log; Quotes has the Pipeline board, Follow-ups and Quote Builder; Customers has Architects; Daily Planner has Tasks, Meetings and Team."],
  ["Top middle: search", "Type a name or phone number (or press Ctrl + K) to find a customer, lead, quotation or project."],
  ["Top right: bell and your letter", "Reminders for timed tasks and meetings; your account, other devices and sign out."],
  ["Help button on every screen", "Says what the screen is for, the steps, and “Show me on this screen”."],
  ["People → Items to Approve", "Records waiting for your decision, and the ones you sent for approval."],
];

/**
 * "Your first week" for each kind of person. Stages hold TASKS ids in the order to learn them; a task the person can't
 * open (no grant) is left out, so the same path fits a Role with fewer or more modules.
 */
export const PATHS = [
  { id: "sales", label: "Sales", who: "Sales Executive, Associate",
    intro: "You bring customers in, follow them up and make quotations. Start with the first four.",
    stages: [
      { title: "Day 1", tasks: ["checkin", "walkin", "walkin-lead", "lead", "call"] },
      { title: "First week", tasks: ["quote", "storewalk", "followups", "task"] },
      { title: "When you are ready", tasks: ["convert", "customer", "catalogue", "send-approval", "approve"] },
    ],
    habits: ["Type the phone number first: it finds a customer who is already in the CRM.", "Give every lead a follow-up date.",
      "Link the customer to every quotation.", "Make a lead from every walk-in who wants a quotation.", "Check in when you arrive, check out when you leave."] },
  { id: "manager", label: "Manager", who: "Manager, team lead",
    intro: "You decide what your team sends you, and keep the team's day moving.",
    stages: [
      { title: "Day 1", tasks: ["checkin", "approve", "team-day"] },
      { title: "First week", tasks: ["sales-tracker", "followups", "task"] },
      { title: "When you are ready", tasks: ["quote", "convert", "customer", "send-approval"] },
    ],
    habits: ["Clear Items to Approve first thing: people are waiting on you.", "Look for deals going quiet and ask the owner to call.",
      "Check in when you arrive, check out when you leave."] },
  { id: "accounts", label: "Accounts", who: "Accountant, Finance Executive",
    intro: "You record the money: receipts, vendor bills, requests and the cashbook.",
    stages: [
      { title: "Day 1", tasks: ["checkin", "accounts-desk", "payment"] },
      { title: "First week", tasks: ["money-request", "vendor-invoice", "approve"] },
      { title: "When you are ready", tasks: ["task", "customer"] },
    ],
    habits: ["Record every receipt the day it comes, with its reference number.", "Check “Waiting on you” on the Accounts Desk first.",
      "Check in when you arrive, check out when you leave."] },
  { id: "reception", label: "Reception", who: "Receptionist",
    intro: "You are the first person a customer meets: write everyone down.",
    stages: [
      { title: "Day 1", tasks: ["checkin", "walkin", "call"] },
      { title: "First week", tasks: ["walkin-lead", "task", "customer", "lead"] },
    ],
    habits: ["Log every walk-in, even if they only look around.", "Type the phone number first.", "Write down missed calls too.",
      "Check in when you arrive, check out when you leave."] },
  { id: "store", label: "Store and delivery", who: "Store keeper, delivery",
    intro: "You receive what vendors send, keep the count right and send goods out.",
    stages: [
      { title: "Day 1", tasks: ["checkin", "goods-in", "stock-count"] },
      { title: "First week", tasks: ["delivery", "vendor-invoice", "task"] },
    ],
    habits: ["Count and check goods before you tap Received.", "Write down anything damaged or short.",
      "Check in when you arrive, check out when you leave."] },
  { id: "admin", label: "Administrator", who: "Owner, administrator",
    intro: "You decide who can do what, and how the company's rules run.",
    stages: [
      { title: "Day 1", tasks: ["roles", "staff-import", "data-check"] },
      { title: "First week", tasks: ["approval-process", "flow", "approve"] },
      { title: "When you are ready", tasks: ["sales-tracker", "team-day", "customer"] },
    ],
    habits: ["Every person needs a Role: no Role means no access.", "Test a flow on one record before you switch it on.",
      "Run Data check after any big data load."] },
  { id: "staff", label: "Everyone else", who: "Anyone",
    intro: "The basics every person in the company uses.",
    stages: [{ title: "Day 1", tasks: ["checkin", "task", "customer", "approve"] }],
    habits: ["Check in when you arrive, check out when you leave.", "Give a task a time to get a reminder."] },
];

export const pathById = (id) => PATHS.find((p) => p.id === id) || PATHS[PATHS.length - 1];

/**
 * Which path fits this person, from what they can open (Roles are the company's own, so names don't decide it).
 * `can` = { access(pageOrPages), act(module, action) } from AuthContext.
 */
export function guideRole(user, can) {
  if (!user) return "staff";
  if (user.role === "admin") return "admin";
  const sells = can.access(["leads", "quotes"]);
  const money = can.access(["invoice-gen", "cashbook"]);      // Role modules only: other money pages are open to all
  if (user.role === "accountant" || (money && !sells)) return "accounts";
  if (sells && (can.act("quotes", "approve") || can.act("leads", "approve"))) return "manager";
  if (sells) return "sales";
  if (can.access(["visitors", "calls"])) return "reception";
  if (can.access("inventory")) return "store";
  return "staff";
}

export const taskById = (id) => TASKS.find((t) => t.id === id);

/** Can this person do the task? Its page grant, the Role module it really needs (`grant`, for pages open to all), and
 * administrator-only setup tasks. */
export const taskAvailable = (t, user, canAccess, canDo) =>
  !!t && (!t.adminOnly || user?.role === "admin") && canAccess(t.perm) && (!t.grant || canAccess(t.grant))
  && (!t.act || !canDo || canDo(t.act[0], t.act[1]));

/** The Help panel's content for an address: the screen's own guide (its task's steps when it names one), or a short
 * general one. */
export function screenGuide(pathname) {
  const path = pathname || "/";
  const s = SCREENS.find((g) => (g.exact ? path === g.match : path === g.match || path.startsWith(`${g.match}/`)
    || (g.match !== "/" && path.startsWith(g.match))));
  if (!s) return null;
  const task = s.task ? taskById(s.task) : null;
  return {
    title: s.title,
    what: s.what || task?.blurb || "",
    steps: s.steps || task?.steps || [],
    tips: s.tips || [],
    tour: s.tour || task?.tour || null,
    taskTitle: task?.title || "",
  };
}
