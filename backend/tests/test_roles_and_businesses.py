from tests.conftest import SHOP


def join(client, owner, other, role):
    return client.post(f"{owner.url}/members", headers=owner.headers,
                       json={"email": other.email, "role": role})


def test_business_lifecycle_is_audited(client, make_tenant):
    owner = make_tenant("o@example.com")
    created = client.post(f"{owner.url}/businesses", json=SHOP, headers=owner.headers)
    assert created.status_code == 201
    url = f"{owner.url}/businesses/{created.json()['id']}"
    updated = client.patch(url, json={"goals": "More sales"}, headers=owner.headers).json()
    assert updated["goals"] == "More sales" and updated["name"] == "My Shop"
    assert client.delete(url, headers=owner.headers).status_code == 204
    assert client.get(url, headers=owner.headers).status_code == 404
    actions = {e["action"] for e in
               client.get(f"{owner.url}/audit-logs", headers=owner.headers).json()}
    assert {"business.created", "business.updated", "business.deleted"} <= actions


def test_bad_business_input_rejected(client, make_tenant):
    owner = make_tenant("o@example.com")
    for bad in ({"website_url": "javascript:alert(1)"}, {"platform": "unknown"}, {"name": "  "}):
        response = client.post(f"{owner.url}/businesses", json={**SHOP, **bad},
                               headers=owner.headers)
        assert response.status_code == 422, bad
    shop = client.post(f"{owner.url}/businesses", json=SHOP, headers=owner.headers).json()
    response = client.patch(f"{owner.url}/businesses/{shop['id']}", json={"name": None},
                            headers=owner.headers)
    assert response.status_code == 422


def test_viewer_can_only_read(client, make_tenant):
    owner, viewer = make_tenant("o@example.com"), make_tenant("v@example.com")
    assert join(client, owner, viewer, "viewer").status_code == 201
    assert client.get(f"{owner.url}/businesses", headers=viewer.headers).status_code == 200
    assert client.post(f"{owner.url}/businesses", json=SHOP,
                       headers=viewer.headers).status_code == 403
    assert client.get(f"{owner.url}/audit-logs", headers=viewer.headers).status_code == 403


def test_member_can_edit_but_not_delete(client, make_tenant):
    owner, member = make_tenant("o@example.com"), make_tenant("m@example.com")
    join(client, owner, member, "member")
    shop = client.post(f"{owner.url}/businesses", json=SHOP, headers=member.headers)
    assert shop.status_code == 201
    assert client.delete(f"{owner.url}/businesses/{shop.json()['id']}",
                         headers=member.headers).status_code == 403


def test_admin_cannot_escalate(client, make_tenant):
    owner, admin, other = (make_tenant(f"{n}@example.com") for n in ("o", "a", "x"))
    join(client, owner, admin, "admin")
    url = f"{owner.url}/members"
    for role in ("owner", "admin"):
        response = client.post(url, json={"email": other.email, "role": role},
                               headers=admin.headers)
        assert response.status_code == 403
    assert client.delete(f"{url}/{owner.user_id}", headers=admin.headers).status_code == 403


def test_last_owner_protected_and_removal_revokes_access(client, make_tenant):
    owner, member = make_tenant("o@example.com"), make_tenant("m@example.com")
    join(client, owner, member, "member")
    assert join(client, owner, member, "viewer").status_code == 409
    url = f"{owner.url}/members"
    assert client.delete(f"{url}/{owner.user_id}", headers=owner.headers).status_code == 409
    assert client.delete(f"{url}/{member.user_id}", headers=owner.headers).status_code == 204
    assert client.get(f"{owner.url}/businesses", headers=member.headers).status_code == 404
