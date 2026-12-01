from datetime import datetime, timedelta

from sqlalchemy import select

from app.ai.assistant import route
from app.models import Notification, Tender
from tests.fixtures import tender_pdf


def test_assistant_routing():
    assert route("Find road construction tenders in West Bengal worth more than 50 lakh", {})[0] == "search_tenders"
    assert route("Which companies frequently win electrical equipment tenders?", {})[0] == "top_bidders"
    assert route("Compare the winning prices of the last 20 similar tenders for laptops", {})[0] == "compare_l1_prices"
    assert route("Analyse this tender and tell me if my company qualifies", {"last_tender_id": "TL-26-000001"}) == ("analyse_eligibility", {"tender_id": "TL-26-000001"})
    assert route("tell me about Sahyadri Infracon", {})[0] == "company_profile"


def test_assistant_conversation_with_followup(client, auth):
    r = client.post("/api/assistant/ask", json={"message": "Show me road construction tenders in Uttar Pradesh"}, headers=auth).json()
    assert r["tool_calls"][0]["name"] == "search_tenders"
    assert "Uttar Pradesh" in r["answer"] or "No tenders" in r["answer"]
    tid = r["thread_id"]
    r2 = client.post("/api/assistant/ask", json={"message": "only above 1 crore", "thread_id": tid}, headers=auth).json()
    assert r2["payload"]["tool"] == "search_tenders"
    f = client.get(f"/api/assistant/threads/{tid}", headers=auth).json()
    assert len(f["messages"]) == 4
    r3 = client.post("/api/assistant/ask", json={"message": "Which companies frequently win road tenders?"}, headers=auth).json()
    assert r3["payload"]["tool"] == "top_bidders"
    r4 = client.post("/api/assistant/ask", json={"message": "Compare the winning prices of the last 10 similar tenders for laptops"}, headers=auth).json()
    assert r4["payload"]["tool"] == "compare_l1_prices"
    r5 = client.post("/api/assistant/ask", json={"message": "Does my company qualify?", "thread_id": tid}, headers=auth).json()
    assert r5["payload"]["tool"] in ("analyse_eligibility", "search_tenders")


def test_alert_lifecycle_and_instant_match(client, new_user, db):
    a = client.post("/api/alerts", headers=new_user, json={"name": "Widgets", "criteria": {"keywords": ["gizmo"]}, "frequency": "instant"}).json()
    assert a["id"]
    from app.ingestion.runner import run_connector
    from app.services.alerts import match_new
    from tests.test_ingestion import ListConnector, rec

    run_connector(db, ListConnector([rec(900, title="Supply of gizmo units for labs", source_tender_id="GZ-1")]), on_new=match_new)
    notes = client.get("/api/notifications", headers=new_user).json()
    assert notes["unread"] >= 1 and "Widgets" in notes["items"][0]["title"]
    assert notes["items"][0]["email_status"] in ("outbox", "sent")
    prev = client.get(f"/api/alerts/{a['id']}/preview", headers=new_user).json()
    assert prev["total"] >= 1
    client.post("/api/notifications/read", headers=new_user)
    assert client.get("/api/notifications", headers=new_user).json()["unread"] == 0


def test_daily_digest_excludes_demo_by_default(client, new_user, admin):
    client.post("/api/alerts", headers=new_user, json={"name": "Roads demo", "criteria": {"keywords": ["road"]}, "frequency": "daily"})
    client.post("/api/alerts", headers=new_user, json={"name": "Roads incl demo", "criteria": {"keywords": ["road"]}, "frequency": "daily", "include_demo_data": True})
    alerts = client.get("/api/alerts", headers=new_user).json()
    p1 = client.get(f"/api/alerts/{[x for x in alerts if x['name'] == 'Roads demo'][0]['id']}/preview", headers=new_user).json()
    p2 = client.get(f"/api/alerts/{[x for x in alerts if x['name'] == 'Roads incl demo'][0]['id']}/preview", headers=new_user).json()
    assert all(t["data_origin"] != "synthetic" for t in p1["items"])
    assert p2["total"] > p1["total"]
    assert client.post("/api/admin/jobs/daily_alerts", headers=admin).status_code == 200


def test_deadline_reminder(client, new_user, db):
    t = db.scalar(select(Tender).where(Tender.status == "active"))
    t.closing_date = datetime.utcnow() + timedelta(hours=20)
    db.commit()
    client.put(f"/api/tenders/{t.id}/save", json={}, headers=new_user)
    from app.services.alerts import deadline_reminders

    assert deadline_reminders(db) >= 1
    items = client.get("/api/notifications", headers=new_user).json()["items"]
    assert any(n["kind"] == "deadline" for n in items)


def test_plan_limits_and_sandbox_upgrade(client, new_user):
    files = [("files", ("NIT.pdf", tender_pdf(), "application/pdf"))]
    assert client.post("/api/documents", headers=new_user, files=files).status_code == 200
    assert client.post("/api/documents", headers=new_user, files=files).status_code == 200
    r = client.post("/api/documents", headers=new_user, files=files)
    assert r.status_code == 402 and r.json()["detail"]["code"] == "limit_reached"
    co = client.post("/api/billing/checkout", json={"plan": "pro"}, headers=new_user).json()
    assert co["amount_inr"] == round(3999 * 1.18, 2)
    bad = client.post("/api/billing/sandbox/pay", json={"order_id": co["order_id"], "card_number": "4000 0000 0000 0002"}, headers=new_user)
    assert bad.status_code == 402
    co = client.post("/api/billing/checkout", json={"plan": "pro"}, headers=new_user).json()
    pay = client.post("/api/billing/sandbox/pay", json={"order_id": co["order_id"], "card_number": "4111 1111 1111 1111"}, headers=new_user).json()
    forged = client.post("/api/billing/verify", json={"order_id": co["order_id"], "payment_id": pay["payment_id"], "signature": "x"}, headers=new_user)
    assert forged.status_code == 400
    v = client.post("/api/billing/verify", json={"order_id": co["order_id"], **pay}, headers=new_user).json()
    assert v["plan"] == "pro"
    assert client.post("/api/documents", headers=new_user, files=files).status_code == 200


def test_admin_can_edit_limits(client, admin):
    assert client.patch("/api/admin/plans/free", json={"limits": {"alerts": 3}}, headers=admin).status_code == 200
    plans = client.get("/api/billing/plans").json()
    free = [p for p in plans if p["code"] == "free"][0]
    assert [f for f in free["features"] if f["feature"] == "alerts"][0]["limit"] == 3
    client.patch("/api/admin/plans/free", json={"limits": {"alerts": 2}}, headers=admin)


def test_team_roles_and_api_keys(client, new_user):
    r = client.post("/api/workspace/members", json={"email": "viewer-x@test.local", "role": "viewer", "temp_password": "Viewer123x"}, headers=new_user)
    assert r.status_code == 402  # free plan: 1 seat
    co = client.post("/api/billing/checkout", json={"plan": "enterprise"}, headers=new_user).json()
    pay = client.post("/api/billing/sandbox/pay", json={"order_id": co["order_id"], "card_number": "4111111111111111"}, headers=new_user).json()
    client.post("/api/billing/verify", json={"order_id": co["order_id"], **pay}, headers=new_user)
    import uuid

    email = f"viewer-{uuid.uuid4().hex[:6]}@test.local"
    r = client.post("/api/workspace/members", json={"email": email, "role": "viewer", "temp_password": "Viewer123x"}, headers=new_user)
    assert r.status_code == 200
    tok = client.post("/api/auth/login", json={"email": email, "password": "Viewer123x"}).json()["access_token"]
    viewer = {"Authorization": f"Bearer {tok}"}
    up = client.post("/api/documents", headers=viewer, files=[("files", ("NIT.pdf", tender_pdf(), "application/pdf"))])
    assert up.status_code == 403
    key = client.post("/api/workspace/api-keys", json={"name": "ERP"}, headers=new_user).json()["key"]
    v1 = client.get("/api/v1/tenders?include_demo=true&q=road", headers={"X-API-Key": key})
    assert v1.status_code == 200 and v1.json()["total"] > 0
    assert client.get("/api/v1/tenders", headers={"X-API-Key": "tl_wrong"}).status_code == 401


def test_dashboard(client, auth):
    d = client.get("/api/dashboard", headers=auth).json()
    assert "upcoming_deadlines" in d and "pipeline" in d and d["active_tenders"] > 0


def test_health(client):
    assert client.get("/api/health").json()["database"] is True
