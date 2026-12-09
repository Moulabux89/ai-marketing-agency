import pytest

from app.config import get_settings
from app.llm.providers import PROVIDERS, Completion, ProviderError
from tests.conftest import SHOP


@pytest.fixture
def shop(client, make_tenant):
    owner = make_tenant("owner@example.com")
    business = client.post(f"{owner.url}/businesses", json=SHOP, headers=owner.headers).json()
    return owner, business["id"]


def plan(client, owner, business_id):
    response = client.post(f"{owner.url}/businesses/{business_id}/plan", headers=owner.headers)
    assert response.status_code == 201, response.text
    return response.json()


def by_title(tasks, text):
    return next(t for t in tasks if text in t["title"])


def usage(client, owner):
    return client.get(f"{owner.url}/ai-usage", headers=owner.headers).json()


@pytest.fixture
def chain(monkeypatch):
    def set_chain(value):
        monkeypatch.setattr(get_settings(), "llm_chain", value)
    return set_chain


class Flaky:
    """Fails a set number of times, then works."""
    def __init__(self, failures):
        self.failures = failures

    def complete(self, model, system, prompt):
        if self.failures > 0:
            self.failures -= 1
            raise ProviderError("temporarily down")
        return Completion("ok", 10, 10)


@pytest.fixture
def provider(monkeypatch):
    def add(name, impl):
        monkeypatch.setitem(PROVIDERS, name, impl)
        from app.llm import providers
        monkeypatch.setitem(providers.PRICES, (name, "m"), (0.0, 0.0))
    return add


def test_plan_creates_tasks_and_is_repeatable(client, shop):
    owner, business_id = shop
    tasks = plan(client, owner, business_id)
    assert len(tasks) == 9
    assert by_title(tasks, "ad campaign")["status"] == "awaiting_approval"
    assert by_title(tasks, "Keyword research")["status"] == "pending"
    assert plan(client, owner, business_id) == []  # nothing duplicated


def test_run_task_records_result_and_usage(client, shop):
    owner, business_id = shop
    task = by_title(plan(client, owner, business_id), "Keyword research")
    done = client.post(f"{owner.url}/tasks/{task['id']}/run", headers=owner.headers).json()
    assert done["status"] == "completed" and done["attempts"] == 1
    assert "MOCK OUTPUT" in done["result"]["text"]
    report = usage(client, owner)
    line = report["by_model"][0]
    assert line["calls"] == 1 and line["tokens_in"] > 0 and line["cost_usd"] == 0
    assert report["spent_usd"] == 0 and report["remaining_usd"] == 5.0
    again = client.post(f"{owner.url}/tasks/{task['id']}/run", headers=owner.headers)
    assert again.status_code == 409  # a finished task cannot run twice


def test_ads_task_needs_approval_before_running(client, shop):
    owner, business_id = shop
    ads = by_title(plan(client, owner, business_id), "ad campaign")
    url = f"{owner.url}/tasks/{ads['id']}"
    assert client.post(url + "/run", headers=owner.headers).status_code == 409
    assert usage(client, owner)["by_model"] == []  # the AI was never called
    assert client.post(url + "/approve", headers=owner.headers).json()["status"] == "approved"
    assert client.post(url + "/approve", headers=owner.headers).status_code == 409
    assert client.post(url + "/run", headers=owner.headers).json()["status"] == "completed"
    log = client.get(f"{owner.url}/audit-logs", headers=owner.headers).json()
    assert "task.approved" in {entry["action"] for entry in log}


def test_rejected_task_never_runs(client, shop):
    owner, business_id = shop
    ads = by_title(plan(client, owner, business_id), "ad campaign")
    url = f"{owner.url}/tasks/{ads['id']}"
    assert client.post(url + "/reject", headers=owner.headers).json()["status"] == "rejected"
    assert client.post(url + "/run", headers=owner.headers).status_code == 409
    assert plan(client, owner, business_id)[0]["title"] == ads["title"]  # may be planned again


def test_only_managers_approve(client, make_tenant, shop):
    owner, business_id = shop
    member = make_tenant("m@example.com")
    client.post(f"{owner.url}/members", headers=owner.headers,
                json={"email": member.email, "role": "member"})
    ads = by_title(plan(client, owner, business_id), "ad campaign")
    url = f"{owner.url}/tasks/{ads['id']}"
    assert client.post(url + "/approve", headers=member.headers).status_code == 403
    assert client.get(f"{owner.url}/ai-usage", headers=member.headers).status_code == 403
    assert client.put(f"{owner.url}/ai-budget", json={"monthly_budget_usd": 99},
                      headers=member.headers).status_code == 403


def test_viewer_cannot_plan_or_run(client, make_tenant, shop):
    owner, business_id = shop
    viewer = make_tenant("v@example.com")
    client.post(f"{owner.url}/members", headers=owner.headers,
                json={"email": viewer.email, "role": "viewer"})
    task = plan(client, owner, business_id)[0]
    assert client.post(f"{owner.url}/businesses/{business_id}/plan",
                       headers=viewer.headers).status_code == 403
    assert client.post(f"{owner.url}/tasks/{task['id']}/run",
                       headers=viewer.headers).status_code == 403
    assert client.get(f"{owner.url}/tasks", headers=viewer.headers).status_code == 200


def test_retry_then_success(client, shop, chain, provider):
    owner, business_id = shop
    provider("flaky", Flaky(failures=2))
    chain("flaky/m")
    task = by_title(plan(client, owner, business_id), "Keyword research")
    url = f"{owner.url}/tasks/{task['id']}/run"
    first = client.post(url, headers=owner.headers).json()
    assert first["status"] == "pending" and "temporarily down" in first["error"]
    assert client.post(url, headers=owner.headers).json()["status"] == "pending"
    last = client.post(url, headers=owner.headers).json()
    assert last["status"] == "completed" and last["attempts"] == 3 and last["error"] is None


def test_task_fails_after_max_attempts(client, shop, chain, provider):
    owner, business_id = shop
    provider("down", Flaky(failures=99))
    chain("down/m")
    plan(client, owner, business_id)
    results = client.post(f"{owner.url}/businesses/{business_id}/run-pending",
                          headers=owner.headers).json()
    keyword = by_title(results, "Keyword research")
    assert keyword["status"] == "failed" and keyword["attempts"] == 3
    assert by_title(results, "SEO audit")["status"] == "completed"  # needs no AI model


def test_fallback_to_next_model(client, shop, chain, provider):
    owner, business_id = shop
    provider("down", Flaky(failures=99))
    chain("down/m,mock/mock-free")
    task = by_title(plan(client, owner, business_id), "Keyword research")
    done = client.post(f"{owner.url}/tasks/{task['id']}/run", headers=owner.headers).json()
    assert done["status"] == "completed" and done["attempts"] == 1
    assert usage(client, owner)["by_model"][0]["provider"] == "mock"


def test_run_pending_skips_unapproved_and_orders_by_priority(client, shop):
    owner, business_id = shop
    plan(client, owner, business_id)
    ran = client.post(f"{owner.url}/businesses/{business_id}/run-pending",
                      headers=owner.headers).json()
    assert len(ran) == 8 and all(t["status"] == "completed" for t in ran)
    assert [t["priority"] for t in ran] == sorted(t["priority"] for t in ran)
    left = client.get(f"{owner.url}/tasks?status=awaiting_approval", headers=owner.headers).json()
    assert [t["agent"] for t in left] == ["ads"]


def test_budget_stops_ai_and_task_can_resume(client, shop, chain):
    owner, business_id = shop
    chain("mock/mock-paid")  # invented test price, see providers.py
    plan(client, owner, business_id)
    set_budget = client.put(f"{owner.url}/ai-budget", json={"monthly_budget_usd": 0.005},
                            headers=owner.headers)
    assert set_budget.json()["budget_usd"] == 0.005
    ran = client.post(f"{owner.url}/businesses/{business_id}/run-pending",
                      headers=owner.headers).json()
    assert ran[0]["status"] == "completed"
    assert ran[-1]["status"] == "pending" and ran[-1]["error"] == "Monthly AI budget reached"
    assert ran[-1]["attempts"] == 0
    report = usage(client, owner)
    assert report["remaining_usd"] == 0 and report["spent_usd"] >= 0.005
    client.put(f"{owner.url}/ai-budget", json={"monthly_budget_usd": 50}, headers=owner.headers)
    resumed = client.post(f"{owner.url}/tasks/{ran[-1]['id']}/run", headers=owner.headers).json()
    assert resumed["status"] == "completed"


def test_zero_budget_switches_ai_off(client, shop):
    owner, business_id = shop
    client.put(f"{owner.url}/ai-budget", json={"monthly_budget_usd": 0}, headers=owner.headers)
    task = by_title(plan(client, owner, business_id), "Keyword research")
    result = client.post(f"{owner.url}/tasks/{task['id']}/run", headers=owner.headers).json()
    assert result["status"] == "pending" and "budget" in result["error"]
    assert usage(client, owner)["by_model"] == []
    bad = client.put(f"{owner.url}/ai-budget", json={"monthly_budget_usd": -1}, headers=owner.headers)
    assert bad.status_code == 422


def test_unpriced_model_is_refused(client, shop, chain):
    owner, business_id = shop
    chain("mock/unknown-model")
    task = by_title(plan(client, owner, business_id), "Keyword research")
    result = client.post(f"{owner.url}/tasks/{task['id']}/run", headers=owner.headers).json()
    assert result["status"] == "pending" and "No price configured" in result["error"]


def test_crash_is_hidden_from_api(client, shop, provider, chain):
    owner, business_id = shop

    class Broken:
        def complete(self, *args):
            raise RuntimeError("secret internal detail")
    provider("broken", Broken())
    chain("broken/m")
    task = by_title(plan(client, owner, business_id), "Keyword research")
    result = client.post(f"{owner.url}/tasks/{task['id']}/run", headers=owner.headers).json()
    assert result["status"] == "failed" and result["error"] == "Internal error"
    assert "secret" not in str(result)


def test_deleting_business_removes_its_tasks(client, shop):
    owner, business_id = shop
    plan(client, owner, business_id)
    client.delete(f"{owner.url}/businesses/{business_id}", headers=owner.headers)
    assert client.get(f"{owner.url}/tasks", headers=owner.headers).json() == []


def test_task_stuck_in_running_can_be_run_again_but_a_fresh_one_cannot(client, make_tenant):
    from datetime import timedelta

    from sqlalchemy import update
    from sqlalchemy.orm import Session

    from app import ceo
    from app.db import get_engine
    from app.models import Task, TaskStatus

    owner = make_tenant("o@example.com")
    business_id = client.post(f"{owner.url}/businesses", headers=owner.headers, json={
        "name": "Shop", "website_url": "https://shop.example.com", "platform": "shopify"}).json()["id"]
    tasks = client.post(f"{owner.url}/businesses/{business_id}/plan", headers=owner.headers).json()
    task_id = next(t["id"] for t in tasks if t["agent"] == "content")

    def set_running(age):
        with Session(get_engine()) as db:
            db.execute(update(Task).where(Task.id == task_id).values(
                status=TaskStatus.RUNNING, updated_at=ceo.now() - age))
            db.commit()

    set_running(timedelta(minutes=2))  # still being worked on: must not start twice
    assert client.post(f"{owner.url}/tasks/{task_id}/run", headers=owner.headers).status_code == 409
    set_running(ceo.STALE_AFTER + timedelta(minutes=1))  # left behind by a crashed server
    response = client.post(f"{owner.url}/tasks/{task_id}/run", headers=owner.headers)
    assert response.status_code == 200 and response.json()["status"] == "completed"


def test_product_descriptions_are_a_draft_and_use_the_given_facts(client, shop):
    owner, business_id = shop
    body = {"products": [{"name": "Ajrak chaddar", "details": "cotton, 2.5 metres, blue and red"},
                         {"name": "Wool shawl", "details": "soft wool"}]}
    response = client.post(f"{owner.url}/businesses/{business_id}/product-descriptions",
                           json=body, headers=owner.headers)
    assert response.status_code == 201, response.text
    task = response.json()
    assert task["status"] == "awaiting_review" and task["kind"] == "product_descriptions"
    assert task["result"]["draft"] is True and "person must check" in task["result"]["note"]
    assert "Ajrak chaddar: cotton, 2.5 metres" in task["description"]


def test_product_descriptions_reject_bad_input_and_other_orgs(client, shop, make_tenant):
    owner, business_id = shop
    url = f"{owner.url}/businesses/{business_id}/product-descriptions"
    assert client.post(url, json={"products": []}, headers=owner.headers).status_code == 422
    six = {"products": [{"name": f"p{i}", "details": "x"} for i in range(6)]}
    assert client.post(url, json=six, headers=owner.headers).status_code == 422
    other = make_tenant("other@example.com")
    ok = {"products": [{"name": "a", "details": "b"}]}
    assert client.post(f"{other.url}/businesses/{business_id}/product-descriptions",
                       json=ok, headers=other.headers).status_code == 404


def test_social_calendar_is_a_draft_with_defaults(client, shop):
    owner, business_id = shop
    url = f"{owner.url}/businesses/{business_id}/social-calendar"
    response = client.post(url, json={}, headers=owner.headers)
    assert response.status_code == 201, response.text
    task = response.json()
    assert task["status"] == "awaiting_review" and task["kind"] == "social_calendar"
    assert task["result"]["draft"] is True and "Nothing is posted" in task["result"]["note"]
    assert "Plan 7 days" in task["description"]
    given = client.post(url, json={"days": 3, "platform": "instagram",
                                   "topics": ["Ajrak chaddar, cotton"]}, headers=owner.headers)
    assert "Plan 3 days" in given.json()["description"]
    assert "Ajrak chaddar, cotton" in given.json()["description"]


def test_social_calendar_rejects_bad_input_and_other_orgs(client, shop, make_tenant):
    owner, business_id = shop
    url = f"{owner.url}/businesses/{business_id}/social-calendar"
    for bad in ({"days": 0}, {"days": 15}, {"platform": "tiktok"},
                {"topics": ["x"] * 6}, {"extra": 1}):
        assert client.post(url, json=bad, headers=owner.headers).status_code == 422
    other = make_tenant("other@example.com")
    assert client.post(f"{other.url}/businesses/{business_id}/social-calendar",
                       json={}, headers=other.headers).status_code == 404


def _draft(client, owner, business_id):
    return client.post(f"{owner.url}/businesses/{business_id}/social-calendar",
                       json={}, headers=owner.headers).json()


def test_draft_needs_final_approval_and_is_never_run_again(client, shop):
    owner, business_id = shop
    task = _draft(client, owner, business_id)
    assert task["status"] == "awaiting_review" and task["finished_at"] is None
    ran = client.post(f"{owner.url}/businesses/{business_id}/run-pending", headers=owner.headers)
    assert task["id"] not in [t["id"] for t in ran.json()]  # a draft is not run again
    assert client.post(f"{owner.url}/tasks/{task['id']}/run", headers=owner.headers).status_code == 409
    approved = client.post(f"{owner.url}/tasks/{task['id']}/approve", headers=owner.headers)
    assert approved.status_code == 200 and approved.json()["status"] == "completed"
    assert approved.json()["finished_at"] is not None
    again = client.post(f"{owner.url}/tasks/{task['id']}/approve", headers=owner.headers)
    assert again.status_code == 409


def test_draft_can_be_rejected_and_only_a_manager_decides(client, shop, make_tenant):
    owner, business_id = shop
    task = _draft(client, owner, business_id)
    other = make_tenant("other@example.com")
    assert client.post(f"{other.url}/tasks/{task['id']}/reject", headers=other.headers).status_code == 404
    rejected = client.post(f"{owner.url}/tasks/{task['id']}/reject", headers=owner.headers)
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"


def test_trim_days_keeps_only_the_days_asked_for():
    from app.agents.registry import trim_days
    text = "Day 1:\nA\n\nDay 2:\nB\n\nDay 3:\nC\n\nDay 4:\nD\n\nDay 10:\nE"
    assert trim_days(text, 3).endswith("C")
    assert "Day 4" not in trim_days(text, 3)
    assert trim_days(text, 10) == text
    assert trim_days("No days here", 3) == "No days here"


def test_competitor_compare_uses_real_checks_and_waits_for_approval(client, shop, monkeypatch):
    import app.agents.tools as tools
    from app.seo.fetcher import BlockedUrl, FetchError
    scores = {"https://shop.example.com/": 70, "https://rival.example.com/": 85}

    def fake(url):
        if "private" in url:
            raise BlockedUrl("blocked")
        if "down" in url:
            raise FetchError("The website took too long to answer")
        return {"url": url, "score": scores.get(url, 60), "counts": {"high": 1},
                "data": {"title": "A fine shop title here", "meta_description": "x", "h1": ["a"],
                         "words": 300, "images": 3, "images_without_alt": 1}, "response_ms": 120}
    monkeypatch.setattr(tools, "audit_site", fake)
    owner, business_id = shop
    url = f"{owner.url}/businesses/{business_id}/competitor-compare"
    body = {"competitor_urls": ["https://rival.example.com/", "https://private.example.com/",
                                "https://down.example.com/"]}
    response = client.post(url, json=body, headers=owner.headers)
    assert response.status_code == 201, response.text
    task = response.json()
    assert task["status"] == "awaiting_review" and task["kind"] == "competitor_compare"
    rows = task["result"]["rows"]
    assert rows[0]["who"] == "Your site" and rows[0]["score"] == 70
    assert rows[1]["score"] == 85 and rows[1]["error"] is None
    assert rows[2]["error"] == "blocked" and "too long" in rows[3]["error"]
    assert "higher than yours by 15" in task["result"]["text"]
    approved = client.post(f"{owner.url}/tasks/{task['id']}/approve", headers=owner.headers)
    assert approved.json()["status"] == "completed"


def test_competitor_compare_rejects_bad_input_and_other_orgs(client, shop, make_tenant):
    owner, business_id = shop
    url = f"{owner.url}/businesses/{business_id}/competitor-compare"
    for bad in ({}, {"competitor_urls": []}, {"competitor_urls": ["not a url"]},
                {"competitor_urls": ["https://a.example.com"] * 4}):
        assert client.post(url, json=bad, headers=owner.headers).status_code == 422
    other = make_tenant("other@example.com")
    ok = {"competitor_urls": ["https://a.example.com"]}
    assert client.post(f"{other.url}/businesses/{business_id}/competitor-compare",
                       json=ok, headers=other.headers).status_code == 404


def test_ads_proposal_is_a_draft_that_spends_nothing(client, shop):
    owner, business_id = shop
    url = f"{owner.url}/businesses/{business_id}/ads-proposal"
    body = {"platform": "instagram", "monthly_budget": 3000, "currency": "pkr",
            "goal": "more orders", "topics": ["Ajrak chaddar, cotton"]}
    response = client.post(url, json=body, headers=owner.headers)
    assert response.status_code == 201, response.text
    task = response.json()
    assert task["status"] == "awaiting_review" and task["kind"] == "ads_proposal"
    assert task["result"]["draft"] is True and task["result"]["spends_money"] is False
    assert "Nothing is spent or launched" in task["result"]["note"]
    assert "3000 PKR (about 100.0 PKR per day)" in task["description"]
    approved = client.post(f"{owner.url}/tasks/{task['id']}/approve", headers=owner.headers)
    assert approved.json()["status"] == "completed"
    assert approved.json()["result"]["spends_money"] is False


def test_ads_proposal_rejects_bad_input_and_other_orgs(client, shop, make_tenant):
    owner, business_id = shop
    url = f"{owner.url}/businesses/{business_id}/ads-proposal"
    good = {"platform": "facebook", "monthly_budget": 1000, "currency": "USD"}
    for bad in ({}, {**good, "platform": "tiktok"}, {**good, "monthly_budget": 0},
                {**good, "monthly_budget": -5}, {**good, "currency": "RUPEES"},
                {key: value for key, value in good.items() if key != "currency"},
                {**good, "topics": ["x"] * 6}, {**good, "extra": 1}):
        assert client.post(url, json=bad, headers=owner.headers).status_code == 422
    other = make_tenant("other@example.com")
    assert client.post(f"{other.url}/businesses/{business_id}/ads-proposal",
                       json=good, headers=other.headers).status_code == 404


def test_find_flags_only_reports_words_the_owner_did_not_give():
    from app.agents.registry import find_flags
    text = "A unique cotton chaddar. Handcrafted in our workshop. Premium quality, 100% cotton."
    assert find_flags(text, "cotton, blue and red") == ["unique", "premium", "handcrafted",
                                                         "workshop", "100%"]
    assert find_flags(text, "Handcrafted cotton, unique design") == ["premium", "workshop", "100%"]
    assert find_flags("Cotton chaddar in blue and red.", "cotton") == []
    assert find_flags("The uniqueness of salesmanship", "") == []  # whole words only


def test_drafts_carry_flags_for_the_reviewer(client, shop, provider, chain):
    class Wordy:
        def complete(self, model, system, prompt):
            return Completion("A unique and traditional cotton chaddar.", 10, 10)
    provider("wordy", Wordy())
    chain("wordy/m")
    owner, business_id = shop
    response = client.post(f"{owner.url}/businesses/{business_id}/product-descriptions",
                           json={"products": [{"name": "Chaddar", "details": "cotton, traditional"}]},
                           headers=owner.headers)
    assert response.status_code == 201, response.text
    assert response.json()["result"]["flags"] == ["unique"]  # "traditional" was given by the owner
    ok = client.post(f"{owner.url}/businesses/{business_id}/social-calendar", json={},
                     headers=owner.headers).json()
    assert ok["result"]["flags"] == ["unique", "traditional"]


def test_site_audit_task_and_its_report_page(client, shop, monkeypatch):
    import app.agents.tools as tools
    fake = {"url": "https://shop.example.com/", "pages_checked": 2, "pages_failed": 1,
            "average_score": 80, "common_issues": [
                {"id": "x", "severity": "medium", "pages": 2, "message": "No <b>meta</b>", "advice": "Add it"}],
            "pages": [
                {"url": "https://shop.example.com/", "score": 80, "counts": {"high": 0, "medium": 1, "low": 0},
                 "issues": [{"severity": "medium", "id": "x", "message": "No <b>meta</b>", "advice": ""}],
                 "error": None},
                {"url": "https://shop.example.com/p", "score": None, "counts": None, "issues": [],
                 "error": "The website took too long to answer"}]}
    seen = {}
    monkeypatch.setattr(tools, "audit_pages", lambda url, max_pages: seen.update(n=max_pages) or fake)
    owner, business_id = shop
    url = f"{owner.url}/businesses/{business_id}/seo-site-audit"
    response = client.post(url, json={"max_pages": 3}, headers=owner.headers)
    assert response.status_code == 201, response.text
    task = response.json()
    assert task["status"] == "completed" and task["kind"] == "seo_site_audit" and seen["n"] == 3
    assert task["result"]["site_report"]["average_score"] == 80
    page = client.get(f"{owner.url}/tasks/{task['id']}/report", headers=owner.headers)
    assert page.status_code == 200 and "80/100" in page.text
    assert "No &lt;b&gt;meta&lt;/b&gt;" in page.text and "<b>meta</b>" not in page.text
    assert "Could not be read" in page.text
    assert "default-src 'none'" in page.headers["content-security-policy"]


def test_site_audit_input_limits_and_other_orgs(client, shop, make_tenant):
    owner, business_id = shop
    url = f"{owner.url}/businesses/{business_id}/seo-site-audit"
    for bad in ({"max_pages": 1}, {"max_pages": 11}, {"extra": 1}):
        assert client.post(url, json=bad, headers=owner.headers).status_code == 422
    other = make_tenant("other@example.com")
    assert client.post(f"{other.url}/businesses/{business_id}/seo-site-audit", json={},
                       headers=other.headers).status_code == 404
    for _ in range(3):
        assert client.post(url, json={}, headers=owner.headers).status_code == 201
    assert client.post(url, json={}, headers=owner.headers).status_code == 429
