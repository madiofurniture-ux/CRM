"""Payment reminders by due date and ageing, and customer feedback after a project closes
(docs/PAYMENT_REMINDERS.md, docs/FEEDBACK.md). Synthetic data."""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import feedback as fbk  # noqa: E402
import notifications as notif  # noqa: E402
import payment_reminders as pr  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
TODAY = date.today()
D = lambda n: (TODAY + timedelta(days=n)).isoformat()   # noqa: E731


# ── the rhythm ─────────────────────────────────────────────────────────────────────────────────────────────────────
def test_reminder_rhythm_before_on_and_after_the_due_date():
    rows = pr.owed([
        {"id": "far", "invoice_no": "INV/1", "customer": "ZZ Far", "balance": 500, "due_date": D(10), "status": "Sent"},
        {"id": "soon", "invoice_no": "INV/2", "customer": "ZZ Soon", "balance": 500, "due_date": D(3), "status": "Sent"},
        {"id": "today", "invoice_no": "INV/3", "customer": "ZZ Today", "balance": 500, "due_date": D(0), "status": "Sent"},
        {"id": "late", "invoice_no": "INV/4", "customer": "ZZ Late Payer", "balance": 125000, "due_date": D(-45),
         "status": "Sent"},
        {"id": "draft", "invoice_no": "", "customer": "ZZ Draft", "balance": 9, "due_date": D(-5), "status": "Draft"},
        {"id": "paid", "invoice_no": "INV/5", "customer": "ZZ Paid", "balance": 0, "due_date": D(-5), "status": "Paid"},
        {"id": "nodue", "invoice_no": "INV/6", "customer": "ZZ No due", "balance": 10, "date": D(-2), "status": "Sent"},
    ], [{"id": "p1", "project_no": "PRJ-1", "customer": "ZZ Site", "amount_pending": 40000, "next_payment_due": D(-8)}])
    plan = {r["id"]: r for r in pr.plan(rows, [], TODAY)}
    assert set(plan) == {"soon", "today", "late", "nodue", "p1"}         # far off, draft and paid ones never
    assert plan["soon"]["stage"] == "before" and plan["soon"]["due_now"]
    assert plan["today"]["stage"] == "due" and "due today" in plan["today"]["message"]
    assert plan["late"]["stage"] == "late" and "Rs. 1,25,000" in plan["late"]["message"] and "45 days" in plan["late"]["message"]
    assert plan["nodue"]["days_overdue"] == 2                             # no due date: due on its invoice date
    assert plan["p1"]["kind"] == "project" and plan["p1"]["stage"] == "overdue"


def test_a_reminder_waits_its_turn_and_stops_after_the_limit():
    rows = pr.owed([{"id": "i", "invoice_no": "INV/9", "customer": "ZZ A", "balance": 10, "due_date": D(-20),
                     "status": "Sent"}], [])
    sent = [{"kind": "invoice", "ref_id": "i", "due_date": D(-20), "at": D(-3)}]
    r = pr.plan(rows, sent, TODAY)[0]
    assert not r["due_now"] and r["why"] == "Reminded 3 days ago"
    r = pr.plan(rows, [{**sent[0], "at": D(-7)}], TODAY)[0]
    assert r["due_now"] and r["sent_count"] == 1
    many = [{**sent[0], "at": D(-30 + k)} for k in range(6)]
    assert pr.plan(rows, many, TODAY)[0]["why"] == "Reminded 6 times already"
    # a reminder sent before the due date doesn't hold back the due-day one
    rows2 = pr.owed([{"id": "j", "invoice_no": "INV/8", "balance": 10, "due_date": D(0), "status": "Sent"}], [])
    assert pr.plan(rows2, [{"kind": "invoice", "ref_id": "j", "due_date": D(0), "at": D(-2)}], TODAY)[0]["due_now"]
    assert pr.clean_settings({"every_days": 999, "before_days": -4})["every_days"] == 60


def test_a_reminder_is_signed_with_its_division():
    rows = pr.owed([{"id": "i1", "invoice_no": "INV/7", "customer": "ZZ Ravi", "balance": 500, "due_date": D(-3),
                     "status": "Sent", "division": "D&W"},
                    {"id": "i2", "invoice_no": "INV/8", "customer": "ZZ Anu", "balance": 500, "due_date": D(-3),
                     "status": "Sent"}], [])
    plan = {r["id"]: r for r in pr.plan(rows, [], TODAY, None, "ZZ Group", {"D&W": "ZZ Doors & Windows"})}
    assert plan["i1"]["message"].endswith("- ZZ Doors & Windows") and "ZZ Group" not in plan["i1"]["message"]
    assert plan["i2"]["message"].endswith("- ZZ Group")                   # no division: the company's name
    assert "Doors & Windows project" in fbk.ask_message({"customer": "ZZ Ravi", "division": "D&W"}, "x", "ZZ")


def test_feedback_rules():
    assert fbk.valid_token(fbk.new_token()) and not fbk.valid_token("fb_x") and not fbk.valid_token("../etc")
    with pytest.raises(fbk.FeedbackError):
        fbk.clean_answer({"rating": 6})
    assert fbk.clean_answer({"rating": "4", "comment": " Good \x07"}) == {"rating": 4, "comment": "Good"}
    with pytest.raises(fbk.FeedbackError):
        fbk.clean_settings({"google_review_url": "javascript:alert(1)"})
    v = fbk.public_view({"customer": "ZZ Ravi Kumar", "rating": 3}, {"name": "ZZ Co"}, "https://g.page/r/x")
    assert v["customer"] == "ZZ" and v["answered"] and v["google_review_url"] == ""      # not happy: no Google link


# ── through the API ────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["reminders"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.delenv("PUBLIC_APP_URL", raising=False)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.invoices.insert_many([
            {"id": "inv1", "tenant_id": T, "invoice_no": "INV/26/1", "customer": "ZZ Payer", "phone": "9000000101",
             "balance": 20000, "total": 20000, "date": D(-40), "due_date": D(-10), "status": "Sent"},
            {"id": "oinv", "tenant_id": "othercorp", "invoice_no": "OC/1", "customer": "OC Secret", "balance": 5,
             "date": D(-5), "due_date": D(-1), "status": "Sent"}])
        await db.projects.insert_one({"id": "pr1", "tenant_id": T, "project_no": "PRJ-0001", "name": "ZZ Villa",
                                      "customer": "ZZ Payer", "phone": "9000000101", "stage": "Closure",
                                      "division": "Furniture", "value": 100000})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def test_a_project_reminder_keeps_its_division(api):
    client, db = api
    asyncio.run(db.projects.update_one({"id": "pr1"}, {"$set": {"division": "D&W", "next_payment_due": D(-3)}}))
    user = {"id": "a1", "tenant_id": T, "name": "boss", "role": "admin"}
    rows = asyncio.run(server._reminder_plan(user, with_projects=True))
    row = next(r for r in rows if r["id"] == "pr1")
    assert row["division"] == "D&W"
    if T == "madio":
        assert row["message"].endswith("- Madio Doors & Windows")


def test_reminder_list_marks_sent_and_stays_in_the_company(api):
    client, db = api
    resp = client.get("/api/payment-reminders", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["whatsapp_connected"] is False
    assert [r["id"] for r in body["rows"]] == ["inv1"] and body["due_now"] == 1
    r = client.post("/api/payment-reminders/sent", headers=ADMIN, json={"kind": "invoice", "id": "inv1"})
    assert r.status_code == 200, r.text
    again = client.get("/api/payment-reminders", headers=ADMIN).json()["rows"][0]
    assert again["due_now"] is False and again["sent_count"] == 1
    assert client.post("/api/payment-reminders/sent", headers=OTHER, json={"kind": "invoice", "id": "inv1"}).status_code == 404
    assert [x["id"] for x in client.get("/api/payment-reminders", headers=OTHER).json()["rows"]] == ["oinv"]
    assert client.put("/api/payment-reminders/settings", headers=ADMIN,
                      json={"auto": True, "before_days": 2, "every_days": 5, "max_reminders": 4}).json()["every_days"] == 5
    assert asyncio.run(server.run_payment_reminders())["sent"] == 0          # WhatsApp not connected: nothing sent


def test_automatic_reminders_go_out_once_when_whatsapp_is_connected(api, monkeypatch):
    client, db = api
    monkeypatch.setenv("WHATSAPP_TOKEN", "x")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "y")
    sent = []
    monkeypatch.setitem(notif._CHANNELS, "whatsapp", lambda to, msg, meta: (sent.append((to, msg)) or ("Sent", "")))
    client.put("/api/payment-reminders/settings", headers=ADMIN, json={"auto": True})
    assert asyncio.run(server.run_payment_reminders())["sent"] == 1
    assert asyncio.run(server.run_payment_reminders())["sent"] == 0          # not again inside the rhythm
    assert sent[0][0] == "9000000101" and "INV/26/1" in sent[0][1] and "10 days overdue" in sent[0][1]


def test_closing_a_project_asks_for_feedback_and_the_customer_answers_once(api):
    client, db = api
    client.put("/api/feedback/settings", headers=ADMIN, json={"google_review_url": "https://g.page/r/zz-review"})
    assert client.get("/api/projects/pr1/feedback", headers=ADMIN).json()["request"] is None
    assert client.put("/api/projects/pr1/stage", headers=ADMIN, json={"stage": "Completed"}).status_code == 200
    req = client.get("/api/projects/pr1/feedback", headers=ADMIN).json()["request"]
    assert req["status"] == "Not sent" and req["customer"] == "ZZ Payer"
    assert client.post("/api/projects/pr1/feedback/sent", headers=ADMIN).json()["status"] == "Sent"
    token = req["token"]
    page = client.get(f"/api/public/feedback/{token}").json()
    assert page["answered"] is False and page["customer"] == "ZZ" and "phone" not in page
    assert client.post(f"/api/public/feedback/{token}", json={"rating": 9}).status_code == 400
    done = client.post(f"/api/public/feedback/{token}", json={"rating": 5, "comment": "Lovely work"}).json()
    assert done["google_review_url"] == "https://g.page/r/zz-review"
    assert client.post(f"/api/public/feedback/{token}", json={"rating": 1}).status_code == 409
    lst = client.get("/api/feedback", headers=ADMIN).json()
    assert lst["summary"] == {"asked": 1, "answered": 1, "average": 5.0, "happy": 1, "unhappy": 0}
    assert lst["rows"][0]["comment"] == "Lovely work"
    assert client.get("/api/feedback", headers=OTHER).json()["rows"] == []
    assert client.get("/api/projects/pr1/feedback", headers=OTHER).status_code == 404
    assert client.get("/api/public/feedback/fb_notarealtokenatall123").status_code == 404
    # moving away and back to Completed doesn't make a second request
    client.put("/api/projects/pr1/stage", headers=ADMIN, json={"stage": "Closure"})
    client.put("/api/projects/pr1/stage", headers=ADMIN, json={"stage": "Completed"})
    assert asyncio.run(db.feedback_requests.count_documents({})) == 1
