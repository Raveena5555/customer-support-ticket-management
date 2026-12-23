import itertools

_counter = itertools.count(1)


def register_and_login(client, role_admin_headers=None, name="User"):
    n = next(_counter)
    email = f"{name.lower()}{n}@example.com"
    r = client.post("/auth/register", json={"email": email, "full_name": name, "password": "Password123"})
    assert r.status_code == 201, r.text
    user_id = r.json()["id"]
    token = client.post("/auth/login", data={"username": email, "password": "Password123"}).json()["access_token"]
    return user_id, {"Authorization": f"Bearer {token}"}


def admin_headers(client):
    r = client.post("/auth/login", data={"username": "admin@example.com", "password": "Test-Admin-Pass-1"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_register_duplicate_and_bad_login(client):
    _, _ = register_and_login(client, name="Dup")
    r = client.post("/auth/register", json={"email": "dup1@example.com", "full_name": "Dup", "password": "Password123"})
    assert r.status_code == 409
    r = client.post("/auth/login", data={"username": "dup1@example.com", "password": "wrong-pass"})
    assert r.status_code == 401


def test_requires_auth(client):
    assert client.get("/tickets").status_code == 401


def test_create_ticket_runs_ai_triage(client):
    _, h = register_and_login(client, name="Cust")
    r = client.post(
        "/tickets",
        json={"title": "Charged twice for subscription", "description": "I was charged twice on my invoice this month, please refund."},
        headers=h,
    )
    assert r.status_code == 201
    ticket = client.get(f"/tickets/{r.json()['id']}", headers=h).json()
    assert ticket["ai_triaged"] is True
    assert ticket["category"] == "billing"
    assert ticket["priority"] == "high"


def test_customer_cannot_see_other_customers_ticket(client):
    _, h1 = register_and_login(client, name="Alice")
    _, h2 = register_and_login(client, name="Bobby")
    t = client.post("/tickets", json={"title": "Package delayed", "description": "My order has not arrived yet."}, headers=h1).json()
    assert client.get(f"/tickets/{t['id']}", headers=h2).status_code == 404
    assert client.get("/tickets", headers=h2).json()["total"] == 0


def test_customer_forbidden_from_analytics_and_staff_actions(client):
    _, h = register_and_login(client, name="Plain")
    assert client.get("/analytics/overview", headers=h).status_code == 403


def test_staff_workflow_assign_resolve_analytics(client):
    admin = admin_headers(client)
    _, cust = register_and_login(client, name="Buyer")
    agent_id, agent = register_and_login(client, name="Agent")
    assert client.patch(f"/auth/users/{agent_id}/role", json={"role": "agent"}, headers=admin).status_code == 200

    t = client.post("/tickets", json={"title": "App crashes on login", "description": "The app shows an error and crashes."}, headers=cust).json()

    r = client.patch(f"/tickets/{t['id']}/assign", json={"assignee_id": agent_id}, headers=agent)
    assert r.status_code == 200 and r.json()["status"] == "in_progress"

    r = client.post(f"/tickets/{t['id']}/suggest-reply", headers=agent)
    assert r.status_code == 200 and r.json()["suggested_reply"]

    r = client.patch(f"/tickets/{t['id']}", json={"status": "resolved"}, headers=agent)
    assert r.json()["resolved_at"] is not None

    data = client.get("/analytics/overview", headers=agent).json()
    assert data["total_tickets"] >= 1
    assert data["avg_resolution_hours"] is not None


def test_internal_comments_hidden_from_customer(client):
    admin = admin_headers(client)
    _, cust = register_and_login(client, name="Owner")
    t = client.post("/tickets", json={"title": "Cannot reset password", "description": "Reset email never arrives."}, headers=cust).json()
    client.post(f"/tickets/{t['id']}/comments", json={"body": "Checked logs, looks like spam filter", "is_internal": True}, headers=admin)
    client.post(f"/tickets/{t['id']}/comments", json={"body": "Please check your spam folder"}, headers=admin)
    client.post(f"/tickets/{t['id']}/comments", json={"body": "Found it, thanks", "is_internal": True}, headers=cust)  # forced public

    customer_view = client.get(f"/tickets/{t['id']}/comments", headers=cust).json()
    admin_view = client.get(f"/tickets/{t['id']}/comments", headers=admin).json()
    assert len(customer_view) == 2 and all(not c["is_internal"] for c in customer_view)
    assert len(admin_view) == 3


def test_filters_pagination_and_search(client):
    _, h = register_and_login(client, name="Filter")
    for i in range(5):
        client.post("/tickets", json={"title": f"Shipping delay number {i}", "description": "My delivery package is delayed again."}, headers=h)
    r = client.get("/tickets?category=shipping&size=2&page=1&q=delay", headers=h).json()
    assert r["total"] == 5 and len(r["items"]) == 2
