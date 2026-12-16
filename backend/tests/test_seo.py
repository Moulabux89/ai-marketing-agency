"""The real SEO code, tested against a small local web server (never the internet)."""
import ipaddress
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.seo import fetcher
from app.seo.analyzer import Page, analyze
from tests.conftest import SHOP

pytestmark = pytest.mark.real_audit

GOOD = """<!doctype html><html lang="en"><head><title>Handmade leather wallets for men</title>
<meta name="description" content="Handmade leather wallets made to last. Free delivery across Pakistan and a one year guarantee on every wallet.">
<meta name="viewport" content="width=device-width, initial-scale=1"><link rel="canonical" href="/">
<meta property="og:title" content="Wallets"><meta property="og:image" content="/a.jpg"></head>
<body><h1>Leather wallets</h1><h2>Why us</h2><img src="a.jpg" alt="Brown wallet"><img src="b.jpg" alt="">
<a href="/shop">Shop</a><a href="https://other.example/x">Other</a><a href="#top">Top</a><script>var many = "words words";</script>
<p>""" + "word " * 320 + "</p></body></html>"
BAD = "<html><head><title>Hi</title></head><body><img src='a.jpg'><img src='b.jpg' alt='ok'><h1>A</h1><h1>B</h1><p>few words</p>"


class Site(BaseHTTPRequestHandler):
    flaky_hits = 0

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path
        if path == "/redirect-private":
            return self._send(302, b"", extra={"Location": "http://169.254.169.254/latest"})
        if path == "/loop":
            return self._send(302, b"", extra={"Location": "/loop"})
        if path == "/robots.txt":
            return self._send(200, b"User-agent: *\nSitemap: /sitemap.xml\n", "text/plain")
        if path == "/slow":  # a shop that keeps answering "too many requests"
            return self._send(429, b"<html><head><title>Too Many Requests</title></head>"
                                   b"<body>Too many requests</body></html>")
        if path == "/gone":
            return self._send(404, b"<html><title>Not found</title></html>")
        if path == "/flaky":  # says "too many requests" once, then works
            Site.flaky_hits += 1
            return self._send(429, b"<html><title>Wait</title></html>") if Site.flaky_hits == 1 \
                else self._send(200, GOOD.encode())
        if path == "/sitemap.xml":
            base = "http://" + self.headers["Host"]
            xml = ("<urlset>" + "".join(f"<url><loc>{base}{p}</loc></url>" for p in (
                "/products/a", "/products/b", "/about", "/cart", "/logo.png", "/slow", "/gone",
                "/flaky")) +
                "<url><loc>https://other.example/products/z</loc></url></urlset>")
            return self._send(200, xml.encode(), "application/xml")
        if path == "/data.json":
            return self._send(200, b"{}", "application/json")
        if path == "/huge":
            return self._send(200, b"<html>" + b"a" * 3_000_000, "text/html")
        if path == "/bad":
            return self._send(200, BAD.encode())
        if path == "/missing":
            return self._send(404, b"<html><title>Not found</title></html>")
        self._send(200, GOOD.encode())

    def _send(self, status, body, ctype="text/html", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass


@pytest.fixture
def site(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real_blocked = fetcher.is_blocked_ip
    # Narrow test exemption: only 127.0.0.1 on the test server's port. Everything else stays blocked.
    monkeypatch.setattr(fetcher, "is_blocked_ip",
                        lambda ip: False if ip == ipaddress.ip_address("127.0.0.1") else real_blocked(ip))
    monkeypatch.setattr(fetcher, "ALLOWED_PORTS", {80, 443, server.server_port})
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.com/", "http://127.0.0.1/", "http://localhost/",
    "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://10.0.0.5/", "http://192.168.1.1/",
    "http://172.16.0.1/", "http://169.254.169.254/latest/meta-data/", "http://100.64.0.1/",
    "http://2130706433/", "http://0.0.0.0/", "http://user:secret@example.com/",
    "http://example.com:22/", "http://example.com:8080/"])
def test_dangerous_addresses_are_blocked(url):
    with pytest.raises(fetcher.BlockedUrl):
        fetcher.fetch(url)


def test_good_page_scores_high(site):
    report = analyze_url(site + "/")
    # The local test site is plain http, so "not HTTPS" is the one expected problem.
    problems = {f["id"] for f in report["findings"] if f["severity"] != "pass"}
    assert problems == {"https"}, problems
    assert report["score"] == 85
    assert report["data"]["title"] == "Handmade leather wallets for men"
    assert report["data"]["images"] == 2 and report["data"]["images_without_alt"] == 0  # alt="" is fine
    assert (report["data"]["internal_links"], report["data"]["external_links"]) == (1, 1)
    assert report["data"]["words"] >= 320 and "words words" not in str(report["data"]["h1"])


def test_bad_page_lists_problems(site):
    report = analyze_url(site + "/bad")
    ids = {f["id"] for f in report["findings"] if f["severity"] != "pass"}
    assert {"https", "title", "description", "viewport", "canonical", "lang", "content", "image_alt",
            "h1", "open_graph"} <= ids
    assert report["score"] < 50


def analyze_url(url):
    from app.seo.audit import audit_site
    return audit_site(url)


def test_error_status_is_reported(site):
    report = analyze_url(site + "/missing")
    assert report["status_code"] == 404
    assert any(f["id"] == "status" and f["severity"] == "high" for f in report["findings"])


def test_robots_and_sitemap_detected(site):
    report = analyze_url(site + "/")
    assert not [f for f in report["findings"] if f["id"] in ("robots_txt", "sitemap")]


def test_redirect_to_private_address_is_blocked(site):
    with pytest.raises(fetcher.BlockedUrl):
        fetcher.fetch(site + "/redirect-private")


def test_redirect_loop_stops(site):
    with pytest.raises(fetcher.FetchError, match="too many"):
        fetcher.fetch(site + "/loop")


def test_non_html_is_rejected(site):
    with pytest.raises(fetcher.FetchError, match="did not return a web page"):
        fetcher.fetch(site + "/data.json")


def test_huge_page_is_cut_at_the_limit(site):
    result = fetcher.fetch(site + "/huge")
    assert result.truncated and len(result.text) <= fetcher.MAX_BYTES


def test_broken_html_does_not_crash():
    report = analyze(Page("https://x.example/", 200, 100, "<html><title>Unclosed <h1>oops <div", True, True))
    assert 0 <= report["score"] <= 100


# ---- through the API ----
def make_business(client, owner, url):
    return client.post(f"{owner.url}/businesses", headers=owner.headers,
                       json={**SHOP, "website_url": url}).json()["id"]


def test_api_audit_returns_report(client, make_tenant, site):
    owner = make_tenant("o@example.com")
    business_id = make_business(client, owner, site + "/")
    response = client.post(f"{owner.url}/businesses/{business_id}/seo-audit", headers=owner.headers)
    assert response.status_code == 201
    task = response.json()
    assert task["status"] == "completed" and task["kind"] == "seo_audit"
    assert task["result"]["report"]["score"] == 85 and "score 85/100" in task["result"]["text"]
    usage = client.get(f"{owner.url}/ai-usage", headers=owner.headers).json()
    assert usage["by_model"] == []  # no AI model was used


def test_api_private_site_fails_immediately(client, make_tenant):
    owner = make_tenant("o@example.com")
    business_id = make_business(client, owner, "http://169.254.169.254/")
    task = client.post(f"{owner.url}/businesses/{business_id}/seo-audit", headers=owner.headers).json()
    assert task["status"] == "failed" and task["attempts"] == 1
    assert "private or internal" in task["error"]


def test_api_unreachable_site_can_be_retried(client, make_tenant, site, monkeypatch):
    owner = make_tenant("o@example.com")
    port = int(site.rsplit(":", 1)[1])
    business_id = make_business(client, owner, f"http://127.0.0.1:{port + 1}/")  # nothing listens here
    monkeypatch.setattr(fetcher, "ALLOWED_PORTS", {80, 443, port, port + 1})
    task = client.post(f"{owner.url}/businesses/{business_id}/seo-audit", headers=owner.headers).json()
    assert task["status"] == "pending" and "Could not connect" in task["error"]
    again = client.post(f"{owner.url}/tasks/{task['id']}/run", headers=owner.headers).json()
    assert again["attempts"] == 2


def test_api_audit_is_rate_limited_and_role_checked(client, make_tenant):
    owner, viewer = make_tenant("o@example.com"), make_tenant("v@example.com")
    client.post(f"{owner.url}/members", headers=owner.headers, json={"email": viewer.email, "role": "viewer"})
    business_id = make_business(client, owner, "http://10.0.0.1/")
    url = f"{owner.url}/businesses/{business_id}/seo-audit"
    assert client.post(url, headers=viewer.headers).status_code == 403
    for _ in range(10):
        assert client.post(url, headers=owner.headers).status_code == 201
    assert client.post(url, headers=owner.headers).status_code == 429


def test_api_audit_is_tenant_isolated(client, make_tenant):
    alice, bob = make_tenant("a@example.com"), make_tenant("b@example.com")
    business_id = make_business(client, alice, "http://10.0.0.1/")
    assert client.post(f"{alice.url}/businesses/{business_id}/seo-audit", headers=bob.headers).status_code == 404
    assert client.post(f"{bob.url}/businesses/{business_id}/seo-audit", headers=bob.headers).status_code == 404


def test_starter_plan_seo_task_uses_the_real_tool(client, make_tenant, site):
    owner = make_tenant("o@example.com")
    business_id = make_business(client, owner, site + "/bad")
    tasks = client.post(f"{owner.url}/businesses/{business_id}/plan", headers=owner.headers).json()
    seo = next(t for t in tasks if t["title"] == "Run an SEO audit")
    assert seo["kind"] == "seo_audit"
    done = client.post(f"{owner.url}/tasks/{seo['id']}/run", headers=owner.headers).json()
    assert done["status"] == "completed" and done["result"]["report"]["score"] < 50


def test_report_page_for_completed_audit(client, make_tenant, site):
    owner = make_tenant("o@example.com")
    business_id = make_business(client, owner, site + "/")
    task = client.post(f"{owner.url}/businesses/{business_id}/seo-audit", headers=owner.headers).json()
    response = client.get(f"{owner.url}/tasks/{task['id']}/report", headers=owner.headers)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    assert "85/100" in response.text and "My Shop" in response.text
    assert "default-src 'none'" in response.headers["content-security-policy"]


def test_report_page_escapes_text_from_the_audited_site():
    from app.seo.analyzer import Page, analyze
    from app.seo.report import render_html
    evil = ('<html lang="en"><head><title>&lt;script&gt;alert(1)&lt;/script&gt;</title>'
            '<meta name="description" content="&quot;&gt;&lt;img src=x onerror=alert(2)&gt;"></head>'
            '<body><h1>&lt;b&gt;hi&lt;/b&gt;</h1></body></html>')
    report = analyze(Page("https://x.example/", 200, 100, evil, False, False))
    page = render_html(report, "<i>Shop</i>", "3 December 2026")
    assert "<script>alert" not in page and "<img src=x" not in page
    assert "<i>Shop</i>" not in page and "&lt;script&gt;alert(1)" in page


def test_report_page_needs_a_completed_audit_and_the_right_org(client, make_tenant):
    alice, bob = make_tenant("a@example.com"), make_tenant("b@example.com")
    business_id = make_business(client, alice, "http://10.0.0.1/")  # blocked, so the task fails
    failed = client.post(f"{alice.url}/businesses/{business_id}/seo-audit", headers=alice.headers).json()
    assert client.get(f"{alice.url}/tasks/{failed['id']}/report", headers=alice.headers).status_code == 409
    assert client.get(f"{bob.url}/tasks/{failed['id']}/report", headers=bob.headers).status_code == 404
    assert client.get(f"{alice.url}/tasks/{failed['id']}/report").status_code in (401, 403)


def test_pick_pages_prefers_products_and_skips_junk():
    from app.seo.site_audit import pick_pages
    found = ["https://shop.example/about", "https://shop.example/products/a?variant=1",
             "https://shop.example/products/a", "https://shop.example/cart",
             "https://shop.example/logo.png", "https://other.example/products/z",
             "https://www.shop.example/products/b", "https://shop.example/", "ftp://shop.example/x",
             "https://shop.example/collections/all"]
    picked = pick_pages("https://shop.example/", found, 10)
    assert picked == ["https://shop.example/products/a", "https://www.shop.example/products/b",
                      "https://shop.example/collections/all", "https://shop.example/about"]
    assert not any(x in " ".join(picked) for x in ("cart", "logo.png", "other.example", "ftp:"))
    assert len(pick_pages("https://shop.example/", found, 2)) == 2


def test_site_audit_checks_several_pages_of_the_local_site(site):
    from app.seo.site_audit import audit_pages
    result = audit_pages(site + "/", 4)
    urls = [row["url"] for row in result["pages"]]
    assert urls[0].rstrip("/") == site and len(urls) == 4
    assert any("/products/" in u for u in urls) and not any("/cart" in u for u in urls)
    assert all(row["error"] is None and row["score"] is not None for row in result["pages"])
    assert result["pages_checked"] == 4 and result["average_score"] is not None
    assert any(issue["id"] == "https" and issue["pages"] >= 2 for issue in result["common_issues"])


def test_site_audit_does_not_score_error_pages(site):
    """A shop that answers 'too many requests' must not get a fake low score."""
    from app.seo.site_audit import audit_pages
    Site.flaky_hits = 0
    result = audit_pages(site + "/", 10)
    rows = {row["url"].replace(site, ""): row for row in result["pages"]}
    assert rows["/slow"]["score"] is None and "slow down" in rows["/slow"]["error"]
    assert rows["/gone"]["score"] is None and "error 404" in rows["/gone"]["error"]
    assert rows["/flaky"]["error"] is None and rows["/flaky"]["score"] is not None  # retry worked
    assert result["pages_failed"] == 2 and result["pages_checked"] == len(rows) - 2
    scored = [row["score"] for row in result["pages"] if row["score"] is not None]
    assert result["average_score"] == round(sum(scored) / len(scored))
    assert {"/products/a", "/products/b"} <= set(rows)
