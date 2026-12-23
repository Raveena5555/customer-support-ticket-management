import pytest

from app.services import email_service
from tests.test_api import admin_headers, register_and_login


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(email_service, "send_email", lambda to, subject, body: sent.append((to, subject)))
    return sent


def test_customer_and_agent_flow(client, outbox):
    admin = admin_headers(client)
    _, cust = register_and_login(client, name="Histcust")
    agent_id, agent = register_and_login(client, name="Histagent")
    client.patch(f"/auth/users/{agent_id}/role", json={"role": "agent"}, headers=admin)
    cust_email = client.get("/auth/me", headers=cust).json()["email"]
    agent_email = client.get("/auth/me", headers=agent).json()["email"]

    t = client.post("/tickets", json={"title": "Refund missing", "description": "My refund has not arrived."}, headers=cust).json()
    url = f"/tickets/{t['id']}"

    client.patch(f"{url}/assign", json={"assignee_id": agent_id}, headers=admin)
    assert [to for to, _ in outbox] == [agent_email, cust_email]

    outbox.clear()
    client.post(f"{url}/comments", json={"body": "private note", "is_internal": True}, headers=agent)
    assert outbox == []
    client.post(f"{url}/comments", json={"body": "We are checking"}, headers=agent)
    client.post(f"{url}/comments", json={"body": "Thank you"}, headers=cust)
    assert [to for to, _ in outbox] == [cust_email, agent_email]

    outbox.clear()
    client.patch(url, json={"priority": "urgent"}, headers=agent)
    assert outbox == []  # priority changes are not emailed
    client.patch(url, json={"status": "closed"}, headers=agent)
    client.patch(url, json={"status": "closed"}, headers=agent)  # no change, no event
    assert [to for to, _ in outbox] == [cust_email]

    staff = client.get(f"{url}/history", headers=agent).json()
    assert [e["field"] for e in staff] == ["assignee", "status", "priority", "status"]
    assert (staff[-1]["old_value"], staff[-1]["new_value"]) == ("in_progress", "closed")
    mine = client.get(f"{url}/history", headers=cust).json()
    assert [e["new_value"] for e in mine] == ["in_progress", "closed"]

    assert client.patch(url, json={"status": "open"}, headers=cust).status_code == 403
    _, other = register_and_login(client, name="Histother")
    assert client.get(f"{url}/history", headers=other).status_code == 404
    assert client.delete(url, headers=admin).status_code == 204  # history is deleted with the ticket
