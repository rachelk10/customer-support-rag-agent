import pytest
from fastapi.testclient import TestClient

import app as app_module
import auth
import rate_limit
from models import AgentState, Category, OutputType, RouterDecision, TriageRequest, WorkerOutput

client = TestClient(app_module.app)
HEADERS = {"Authorization": "Bearer token"}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("STAFF_EMAILS", "staff@example.com")
    rate_limit._recent.clear()
    state = AgentState(
        request=TriageRequest(message="hello"),
        router_decision=RouterDecision(category=Category.greeting, confidence_score=1, reason="x"),
        worker_output=WorkerOutput(output_type=OutputType.reply, reply_text="hi"),
    )
    monkeypatch.setattr(app_module, "_run_until_hitl", lambda message: (state, False))
    monkeypatch.setattr(app_module.pending_store, "count_today", lambda: 1)


def send(ip="1.1.1.1", message="hello"):
    return client.post("/contact", json={"message": message}, headers={"X-Forwarded-For": ip}).status_code


def test_pending_needs_login():
    assert client.get("/pending").status_code == 401


def test_staff_sees_pending(monkeypatch):
    monkeypatch.setattr(auth.id_token, "verify_oauth2_token",
                        lambda *a: {"email": "staff@example.com", "email_verified": True})
    monkeypatch.setattr(app_module.pending_store, "list_pending", lambda: [{"request_id": "1"}])
    assert client.get("/pending", headers=HEADERS).json() == [{"request_id": "1"}]


def test_sixth_message_in_a_minute_is_blocked():
    assert [send() for _ in range(6)] == [200] * 5 + [429]
    assert send(ip="2.2.2.2") == 200


def test_faked_address_does_not_bypass_limit():
    assert [send(ip=f"9.9.9.{i}, 1.1.1.1") for i in range(6)][-1] == 429


def test_daily_limit(monkeypatch):
    monkeypatch.setattr(app_module.pending_store, "count_today", lambda: rate_limit.PER_DAY + 1)
    assert send() == 429


def test_long_message_is_rejected():
    assert send(message="x" * 1001) == 422


def test_staff_page_has_client_id():
    page = client.get("/staff").text
    assert "client-id" in page and "__GOOGLE_CLIENT_ID__" not in page


def test_chat_page_is_public():
    response = client.get("/")
    assert response.status_code == 200
    assert "סוכן AI לשירות לקוחות" in response.text
