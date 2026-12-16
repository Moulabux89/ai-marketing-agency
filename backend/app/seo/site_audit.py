"""Audits several pages of one website: the home page plus other pages found on it.

Product pages are picked first because they are the pages that sell. Every page goes
through the same safe fetcher (private addresses are refused, redirects re-checked).
"""
import re
import time
from collections import Counter
from urllib.parse import urljoin, urlsplit

from . import analyzer, fetcher
from .audit import audit_site

SKIP_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".pdf", ".css", ".js",
                   ".xml", ".zip", ".mp4", ".ico", ".json", ".txt")
SKIP_WORDS = ("/cart", "/checkout", "/account", "/login", "/register", "/search", "/wp-admin",
              "/admin", "/password")
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
PAUSE_SECONDS = 1.0  # be polite: a short pause before each extra page
RETRY_WAIT_SECONDS = 4.0  # waiting time when a shop answers "too many requests"


def _host(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _priority(path: str) -> int:
    if "/products/" in path or "/product/" in path:
        return 0
    if "/collections/" in path or "/category/" in path or "/pages/" in path:
        return 1
    return 2


def pick_pages(home_url: str, candidates: list[str], limit: int) -> list[str]:
    """Same-site HTML-looking addresses, product pages first, without duplicates."""
    home_key = urlsplit(home_url)._replace(query="", fragment="").geturl().rstrip("/")
    seen, picked = {home_key}, []
    for url in candidates:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or _host(url) != _host(home_url):
            continue
        path = parts.path.lower()
        if path.endswith(SKIP_EXTENSIONS) or any(word in path for word in SKIP_WORDS):
            continue
        clean = parts._replace(query="", fragment="").geturl()
        if clean.rstrip("/") in seen:
            continue
        seen.add(clean.rstrip("/"))
        picked.append(clean)
    picked.sort(key=lambda u: _priority(urlsplit(u).path.lower()))  # stable: keeps page order
    return picked[:limit]


def _sitemap_urls(home_url: str) -> list[str]:
    """Addresses listed in /sitemap.xml (one level of sitemap index is followed)."""
    try:
        first = fetcher.fetch(urljoin(home_url, "/sitemap.xml"), html_only=False, max_bytes=500_000)
    except fetcher.FetchError:
        return []
    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", first.text) if first.status == 200 else []
    child_maps = [u for u in locs if u.lower().endswith(".xml")]
    if not child_maps:
        return locs
    chosen = next((u for u in child_maps if "product" in u.lower()), child_maps[0])
    try:
        child = fetcher.fetch(chosen, html_only=False, max_bytes=500_000)
    except fetcher.FetchError:
        return []
    return re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", child.text) if child.status == 200 else []


def _row(report: dict) -> dict:
    data = report.get("data", {})
    issues = [{"severity": f["severity"], "id": f["id"], "message": f["message"],
               "advice": f.get("advice", "")}
              for f in report.get("findings", []) if f["severity"] != "pass"]
    issues.sort(key=lambda i: SEVERITY_ORDER.get(i["severity"], 9))
    return {"url": report["url"], "score": report["score"], "counts": report["counts"],
            "title": data.get("title"), "title_length": len(data.get("title") or ""),
            "has_meta_description": bool(data.get("meta_description")),
            "words": data.get("words"), "issues": issues, "error": None}


def _read_page(page_url: str) -> fetcher.Fetched:
    """Read one page. If the site says 'too many requests' (429), wait once and try again."""
    fetched = fetcher.fetch(page_url)
    if fetched.status == 429:
        time.sleep(RETRY_WAIT_SECONDS)
        fetched = fetcher.fetch(page_url)
    return fetched


def audit_pages(url: str, max_pages: int) -> dict:
    """Audit the home page and up to max_pages - 1 other pages."""
    home = audit_site(url)  # raises FetchError / BlockedUrl: nothing useful without it
    home_fetch = fetcher.fetch(home["url"])  # second read, only to get the links
    candidates = analyzer.internal_links(home_fetch.text, home_fetch.url)
    if len(candidates) < max_pages:
        candidates += _sitemap_urls(home["url"])
    others = pick_pages(home["url"], candidates, max_pages - 1)
    rows = [_row(home)]
    for page_url in others:
        time.sleep(PAUSE_SECONDS)
        try:
            fetched = _read_page(page_url)
            if fetched.status == 429:
                raise fetcher.FetchError("The website asked us to slow down (error 429). "
                                         "Run the audit again later; this page was not scored")
            if fetched.status >= 400:  # an error page says nothing about the real page
                raise fetcher.FetchError(f"The page answered with error {fetched.status}, "
                                         "so it was not scored")
            report = analyzer.analyze(analyzer.Page(fetched.url, fetched.status, fetched.elapsed_ms,
                                                    fetched.text, True, True))
            rows.append(_row(report))
        except fetcher.FetchError as error:  # includes BlockedUrl: this page only
            rows.append({"url": page_url, "score": None, "counts": None, "issues": [],
                         "error": str(error)})
    ok = [r for r in rows if r["error"] is None]
    seen: Counter = Counter()
    first: dict[str, dict] = {}
    for row in ok:
        for issue in row["issues"]:
            seen[issue["id"]] += 1
            first.setdefault(issue["id"], issue)
    common = sorted(({"id": key, "severity": first[key]["severity"], "pages": count,
                      "message": first[key]["message"], "advice": first[key]["advice"]}
                     for key, count in seen.items() if count >= 2),
                    key=lambda c: (SEVERITY_ORDER.get(c["severity"], 9), -c["pages"]))
    average = round(sum(r["score"] for r in ok) / len(ok)) if ok else None
    return {"url": home["url"], "pages_checked": len(ok), "pages_failed": len(rows) - len(ok),
            "average_score": average, "pages": rows, "common_issues": common}


def summarize_site(result: dict) -> str:
    lines = [f"Site audit of {result['url']}: {result['pages_checked']} pages checked, "
             f"average score {result['average_score']}/100."]
    for row in result["pages"]:
        lines.append(f"- {row['url']}: " + (f"could not be read ({row['error']})"
                                             if row["error"] else f"{row['score']}/100"))
    for issue in result["common_issues"][:5]:
        lines.append(f"Seen on {issue['pages']} pages [{issue['severity']}]: {issue['message']}")
    return "\n".join(lines)
