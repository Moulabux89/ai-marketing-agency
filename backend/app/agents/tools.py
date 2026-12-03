"""Agent abilities that do real work without an AI model."""
from ..models import Business
from ..seo.analyzer import summarize
from ..seo.audit import audit_site


def run_seo_audit(business: Business) -> dict:
    report = audit_site(business.website_url)
    return {"text": summarize(report), "agent": "SEO Manager", "report": report}
