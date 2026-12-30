import pytest
from fastapi.testclient import TestClient

import app as app_module
import auth

client = TestClient(app_module.app)
URL = "/contact/some-id/approve"
HEADERS = {"Authorization": "Bearer token"}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("STAFF_EMAILS", "staff@example.com")
    monkeypatch.setattr(app_module.pending_store, "pop", lambda _id: None)


def login_as(monkeypatch, email):
    monkeypatch.setattr(
        auth.id_token, "verify_oauth2_token",
        lambda *a: {"email": email, "email_verified": True},
    )


def test_no_token():
    assert client.post(URL, json={"approved": True}).status_code == 401


def test_fake_token():
    assert client.post(URL, json={"approved": True}, headers=HEADERS).status_code == 401


def test_not_staff(monkeypatch):
    login_as(monkeypatch, "customer@example.com")
    assert client.post(URL, json={"approved": True}, headers=HEADERS).status_code == 403


def test_staff_passes_auth(monkeypatch):
    login_as(monkeypatch, "staff@example.com")
    assert client.post(URL, json={"approved": True}, headers=HEADERS).status_code == 404
