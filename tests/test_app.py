"""End-to-end tests of the web application with a fake AI provider (no network, no API key needed)."""
import json
import os

from app.auth import hash_password

os.environ["SECRET_KEY"] = "test-secret"
os.environ["APP_USERS"] = json.dumps({"nurse": hash_password("correct-horse-battery")})
os.environ["PUBLIC_ACCESS"] = "false"
os.environ["AI_HOURLY_LIMIT"] = "2"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ai  # noqa: E402
from app.main import app  # noqa: E402


class FakeProvider:
    def __init__(self):
        self.last_user = None

    def generate(self, system, user):
        self.last_user = user
        return ai.Answer(text="**Treatment**\n- Use artemether-lumefantrine [S1]", provider="fake", model="fake-1")


@pytest.fixture()
def client():
    return TestClient(app)


def login(client, password="correct-horse-battery"):
    return client.post("/login", data={"username": "nurse", "password": password}, follow_redirects=False)


def test_requires_login(client):
    assert client.get("/", follow_redirects=False).headers["location"] == "/login"
    assert client.get("/api/search?q=malaria").status_code == 401


def test_wrong_password(client):
    r = login(client, "wrong")
    assert r.headers["location"] == "/login?error=invalid"
    assert client.get("/api/me").status_code == 401


def test_search_and_reading(client):
    login(client)
    data = client.get("/api/search?q=severe malaria pregnancy").json()
    assert data["results"], "expected results"
    top = data["results"][0]
    assert top["chapter_number"] == "14"
    section = client.get(f"/api/sections/{top['section_id']}").json()
    assert "malaria" in section["text"].lower()
    assert 254 <= section["page_start"] <= 271


def test_chapters_and_medicines(client):
    login(client)
    chapters = client.get("/api/chapters").json()
    assert any(c["title"] == "Malaria" for c in chapters)
    meds = client.get("/api/medicines?q=amoxicillin").json()
    amox = next(m for m in meds if m["name"] == "Amoxicillin")
    assert "59" in amox["pages"].split(", ")
    assert amox["eml"], "Amoxicillin should be on the Essential Medicines List"


def test_ask_uses_edliz_passages(client, monkeypatch):
    login(client)
    fake = FakeProvider()
    monkeypatch.setattr(ai, "get_provider", lambda: fake)
    r = client.post("/api/ask", json={"question": "First-line treatment for uncomplicated malaria?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sources"] and body["provider"] == "fake"
    assert "[S1]" in fake.last_user and "Malaria" in fake.last_user


def test_ask_rate_limit(client, monkeypatch):
    login(client)
    monkeypatch.setattr(ai, "get_provider", lambda: FakeProvider())
    codes = [client.post("/api/ask", json={"question": "hypertension treatment adults"}).status_code for _ in range(4)]
    assert 429 in codes


def test_security_headers(client):
    r = client.get("/login")
    assert r.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in r.headers["content-security-policy"]
