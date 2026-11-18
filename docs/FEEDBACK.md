# Customer feedback after a project closes

When a project moves to **Completed**, a feedback request is made for it (once; moving it back and forward again
doesn't make another). On the project page, **Customer feedback** → **Ask on WhatsApp** opens your WhatsApp with a
thank-you message and the customer's own link; **Copy link** copies it. A project closed before this existed can be
asked from the same card (**Ask now**).

The customer opens `crm.madio.in/f/<link>` without signing in, picks 1–5 stars and can add a comment, once. If they
give 4 or 5 stars and the company has set its **Google review link**, they are offered "Write a Google review" (the
review is theirs to write; nothing is posted for them). 1–2 stars show as **Unhappy** on the list, to call them.

**Delivery → Customer Feedback** (`/feedback`, projects grant): every request with stars and comments, the average,
filters (waiting / answered / unhappy). An administrator sets the Google review link there (Google Business Profile →
"Ask for reviews" gives it) and can turn off making requests on Completed.

The customer's page shows the company's name and logo, the customer's first name and the project number only: never
money, staff or anything else. The link is the key (`fb_` + 24 random characters).

Automatic sending: when WhatsApp Business is connected and `PUBLIC_APP_URL` (e.g. `https://crm.madio.in`) is set on the
server, the request is sent the moment the project is Completed. Otherwise staff send it as above.

## Where
`backend/feedback.py` (rules), "Customer feedback" block of `server.py` (`_feedback_on_close`, called from both project
updates; `GET|POST /projects/{id}/feedback`, `POST /projects/{id}/feedback/sent`, `GET /feedback`,
`PUT /feedback/settings`, public `GET|POST /public/feedback/{token}`), collection `feedback_requests`, settings key
`feedback`. Screens: `components/projects/ProjectFeedback.jsx` (project page), `pages/Feedback.jsx`,
`pages/PublicFeedback.jsx` (`/f/:token`). Tests: `backend/tests/test_reminders_and_feedback.py`, `PublicFeedback.test.jsx`.
