"""Agent abilities that do real work without an AI model."""
from ..models import Business
from ..seo.analyzer import summarize
from ..seo.audit import audit_site
from ..seo.site_audit import audit_pages, summarize_site
from ..seo.fetcher import BlockedUrl, FetchError


def run_seo_audit(business: Business) -> dict:
    report = audit_site(business.website_url)
    return {"text": summarize(report), "agent": "SEO Manager", "report": report}


def _row(url: str, report: dict) -> dict:
    data = report.get("data", {})
    return {"url": report.get("url", url), "score": report.get("score"),
            "high_issues": report.get("counts", {}).get("high"),
            "title_length": len(data.get("title") or ""),
            "has_meta_description": bool(data.get("meta_description")),
            "h1_count": len(data.get("h1", [])), "words": data.get("words"),
            "images_without_alt": data.get("images_without_alt"),
            "response_ms": report.get("response_ms"), "error": None}


def run_competitor_compare(business: Business, urls: list[str]) -> dict:
    """Audit the client's page and up to 3 competitor pages with the same checklist.

    Real data, no AI model. A competitor page that cannot be read gets a row with an
    error instead of failing the whole comparison.
    """
    own = _row(business.website_url, audit_site(business.website_url))  # may raise: retry later
    rows = [{"who": "Your site", **own}]
    for url in urls:
        try:
            rows.append({"who": "Competitor", **_row(url, audit_site(url))})
        except BlockedUrl as error:
            rows.append({"who": "Competitor", "url": url, "error": str(error)})
        except FetchError as error:
            rows.append({"who": "Competitor", "url": url, "error": str(error)})
    lines = [f"Your site: {own['score']}/100 ({own['url']})"]
    for row in rows[1:]:
        if row.get("error"):
            lines.append(f"Competitor {row['url']}: could not be read ({row['error']})")
            continue
        diff = row["score"] - own["score"]
        verdict = ("higher than yours by " + str(diff)) if diff > 0 else (
            "lower than yours by " + str(-diff) if diff < 0 else "the same as yours")
        lines.append(f"Competitor {row['url']}: {row['score']}/100, {verdict}")
    lines.append("This compares one page each with our own SEO checklist. It does not show "
                 "Google rankings, traffic, keywords or backlinks.")
    return {"text": "\n".join(lines), "agent": "Competitor Research", "rows": rows,
            "draft": True, "note": "Real page checks, not AI guesses. A person must still "
                                   "review and approve this comparison."}


def run_site_audit(business: Business, max_pages: int) -> dict:
    """Audit the home page and other pages of the client's site. No AI model needed."""
    result = audit_pages(business.website_url, max_pages)
    return {"text": summarize_site(result), "agent": "SEO Manager", "site_report": result}
