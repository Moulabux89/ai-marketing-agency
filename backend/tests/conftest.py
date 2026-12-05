import os

# TEST_DATABASE_URL lets the same tests run on PostgreSQL. The database it
# names is wiped, so never point it at real data.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test.db")
os.environ["SECRET_KEY"] = "test-only-secret-key-not-for-production-use"
os.environ["LLM_CHAIN"] = "mock/mock-free"
os.environ["OLLAMA_URL"] = "http://127.0.0.1:9"
import pytest
from fastapi.testclient import TestClient

from app.db import Base, get_engine
from app.main import app
from app.security import login_limiter, seo_limiter

PASSWORD = "correct-horse-battery"


@pytest.fixture
def client():
    Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
    login_limiter.reset()
    seo_limiter.reset()
    with TestClient(app) as test_client:
        yield test_client


class Tenant:
    def __init__(self, client, email, org_name):
        response = client.post("/api/v1/auth/register", json={
            "email": email, "password": PASSWORD,
            "full_name": "Test User", "organization_name": org_name})
        assert response.status_code == 201, response.text
        self.headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        me = client.get("/api/v1/auth/me", headers=self.headers).json()
        self.user_id, self.email = me["id"], me["email"]
        self.org_id = me["organizations"][0]["id"]
        self.url = f"/api/v1/organizations/{self.org_id}"


@pytest.fixture
def make_tenant(client):
    return lambda email, org="Org": Tenant(client, email, org)


SHOP = {"name": "My Shop", "website_url": "https://shop.example.com", "platform": "shopify"}


@pytest.fixture(autouse=True)
def no_real_websites(monkeypatch, request):
    """Tests must not touch the internet. Tests that exercise the real audit code
    are marked real_audit and talk to a local test server instead."""
    if "real_audit" in request.keywords:
        return
    import app.agents.tools as tools
    monkeypatch.setattr(tools, "audit_site", lambda url: {
        "url": url, "score": 90, "counts": {"high": 0, "medium": 1, "low": 0},
        "findings": [{"id": "x", "severity": "medium", "message": "stub", "advice": ""}]})
