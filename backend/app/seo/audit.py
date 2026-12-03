"""Runs a full audit of one website address."""
from urllib.parse import urljoin

from . import analyzer, fetcher


def audit_site(url: str) -> dict:
    main = fetcher.fetch(url)  # raises FetchError / BlockedUrl
    has_robots = has_sitemap = False
    robots_text = ""
    try:
        robots = fetcher.fetch(urljoin(main.url, "/robots.txt"), html_only=False, max_bytes=200_000)
        has_robots = robots.status == 200 and "html" not in robots.content_type
        robots_text = robots.text if has_robots else ""
    except fetcher.FetchError:
        pass
    has_sitemap = any(line.strip().lower().startswith("sitemap:") for line in robots_text.splitlines())
    if not has_sitemap:
        try:
            has_sitemap = fetcher.fetch(urljoin(main.url, "/sitemap.xml"), html_only=False,
                                        max_bytes=50_000).status == 200
        except fetcher.FetchError:
            pass
    report = analyzer.analyze(analyzer.Page(main.url, main.status, main.elapsed_ms, main.text,
                                            has_robots, has_sitemap))
    report["truncated"] = main.truncated
    return report
