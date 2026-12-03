"""The most important tests: one client must never reach another client's data."""
from tests.conftest import SHOP


def test_outsider_cannot_touch_another_tenant(client, make_tenant):
    alice, bob = make_tenant("alice@example.com"), make_tenant("bob@example.com")
    shop = client.post(f"{alice.url}/businesses", json=SHOP, headers=alice.headers).json()
    one = f"{alice.url}/businesses/{shop['id']}"
    attempts = [
        ("get", f"{alice.url}/businesses", None),
        ("post", f"{alice.url}/businesses", SHOP),
        ("get", one, None),
        ("patch", one, {"name": "Hacked"}),
        ("delete", one, None),
        ("get", f"{alice.url}/members", None),
        ("post", f"{alice.url}/members", {"email": bob.email, "role": "owner"}),
        ("delete", f"{alice.url}/members/{alice.user_id}", None),
        ("get", f"{alice.url}/audit-logs", None),
    ]
    for method, url, body in attempts:
        response = client.request(method, url, json=body, headers=bob.headers)
        assert response.status_code == 404, (method, url, response.text)
    assert client.get(one, headers=alice.headers).json()["name"] == "My Shop"


def test_business_id_cannot_be_used_through_own_organization(client, make_tenant):
    alice, bob = make_tenant("alice@example.com"), make_tenant("bob@example.com")
    shop = client.post(f"{alice.url}/businesses", json=SHOP, headers=alice.headers).json()
    sneaky = f"{bob.url}/businesses/{shop['id']}"
    assert client.get(sneaky, headers=bob.headers).status_code == 404
    assert client.patch(sneaky, json={"name": "x"}, headers=bob.headers).status_code == 404
    assert client.delete(sneaky, headers=bob.headers).status_code == 404
    assert client.get(f"{bob.url}/businesses", headers=bob.headers).json() == []


def test_tenant_cannot_be_chosen_in_request_body(client, make_tenant):
    alice, bob = make_tenant("alice@example.com"), make_tenant("bob@example.com")
    response = client.post(f"{bob.url}/businesses", headers=bob.headers,
                           json={**SHOP, "organization_id": alice.org_id})
    assert response.status_code == 422


def test_audit_log_only_shows_own_tenant(client, make_tenant):
    alice, bob = make_tenant("alice@example.com"), make_tenant("bob@example.com")
    client.post(f"{alice.url}/businesses", json=SHOP, headers=alice.headers)
    bob_log = client.get(f"{bob.url}/audit-logs", headers=bob.headers).json()
    assert [entry["action"] for entry in bob_log] == ["user.registered"]


def test_tasks_and_usage_are_isolated(client, make_tenant):
    alice, bob = make_tenant("alice@example.com"), make_tenant("bob@example.com")
    shop = client.post(f"{alice.url}/businesses", json=SHOP, headers=alice.headers).json()
    tasks = client.post(f"{alice.url}/businesses/{shop['id']}/plan",
                        headers=alice.headers).json()
    task_url = f"{alice.url}/tasks/{tasks[0]['id']}"
    for method, url in [
        ("post", f"{alice.url}/businesses/{shop['id']}/plan"),
        ("post", f"{alice.url}/businesses/{shop['id']}/run-pending"),
        ("get", f"{alice.url}/tasks"), ("get", task_url),
        ("post", task_url + "/run"), ("post", task_url + "/approve"),
        ("post", task_url + "/reject"), ("get", f"{alice.url}/ai-usage"),
        ("put", f"{alice.url}/ai-budget"),
    ]:
        response = client.request(method, url, headers=bob.headers,
                                  json={"monthly_budget_usd": 1000} if method == "put" else None)
        assert response.status_code == 404, (method, url)
    # Bob's own URLs must not reach Alice's task or business either.
    assert client.get(f"{bob.url}/tasks/{tasks[0]['id']}", headers=bob.headers).status_code == 404
    assert client.post(f"{bob.url}/tasks/{tasks[0]['id']}/run", headers=bob.headers).status_code == 404
    assert client.post(f"{bob.url}/businesses/{shop['id']}/plan",
                       headers=bob.headers).status_code == 404
    assert client.get(f"{bob.url}/tasks", headers=bob.headers).json() == []
    assert client.get(task_url, headers=alice.headers).json()["status"] == "pending"
    assert client.get(f"{alice.url}/ai-usage", headers=alice.headers).json()["budget_usd"] == 5.0
