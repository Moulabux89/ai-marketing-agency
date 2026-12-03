"""Turns a finished SEO audit into one printable page a client can read.

Everything that came from the audited website (title, headings, descriptions)
is untrusted text, so every value is escaped before it goes into the page.
"""
from html import escape

LABELS = {"high": "Fix first", "medium": "Should fix", "low": "Nice to fix", "pass": "Good"}
ORDER = {"high": 0, "medium": 1, "low": 2, "pass": 3}

CSS = """
body{font:16px/1.55 system-ui,Segoe UI,Arial,sans-serif;color:#1d2530;margin:0;background:#f4f5f3}
main{max-width:760px;margin:0 auto;padding:32px 20px 56px}
h1{font-size:28px;margin:0 0 4px}h2{font-size:19px;margin:32px 0 10px}
.muted{color:#5b6573;margin:0}
.score{display:flex;gap:20px;align-items:center;background:#fff;border:1px solid #d9ddd8;
border-radius:8px;padding:18px 22px;margin-top:22px}
.score b{font-size:46px;line-height:1}
.item{background:#fff;border:1px solid #d9ddd8;border-left-width:5px;border-radius:6px;
padding:10px 14px;margin:8px 0}
.item p{margin:2px 0}.item .advice{color:#3d4756}
.high{border-left-color:#b3261e}.medium{border-left-color:#c77700}
.low{border-left-color:#8a8f98}.pass{border-left-color:#2e7d4f}
.tag{font-size:13px;font-weight:600}
table{border-collapse:collapse;width:100%;background:#fff}
td{border:1px solid #d9ddd8;padding:6px 10px;vertical-align:top}td:first-child{width:38%;color:#5b6573}
footer{margin-top:36px;font-size:14px;color:#5b6573}
@media print{body{background:#fff}.score,.item,table{break-inside:avoid}}
"""


def _row(label: str, value) -> str:
    return f"<tr><td>{escape(label)}</td><td>{escape(str(value)) if value not in (None, '') else '-'}</td></tr>"


def render_html(report: dict, business_name: str, audit_date: str) -> str:
    counts = report.get("counts", {})
    findings = sorted(report.get("findings", []), key=lambda f: ORDER.get(f.get("severity"), 9))
    items = []
    for f in findings:
        severity = f.get("severity") if f.get("severity") in LABELS else "low"
        advice = f"<p class='advice'>{escape(f['advice'])}</p>" if f.get("advice") else ""
        items.append(f"<div class='item {severity}'><p><span class='tag'>{LABELS[severity]}</span></p>"
                     f"<p>{escape(f.get('message', ''))}</p>{advice}</div>")
    data = report.get("data", {})
    facts = "".join([
        _row("Page title", data.get("title")),
        _row("Meta description", data.get("meta_description")),
        _row("Main heading (h1)", "; ".join(data.get("h1", []))),
        _row("Words on the page", data.get("words")),
        _row("Images (without alt text)", f"{data.get('images', 0)} ({data.get('images_without_alt', 0)})"),
        _row("Download time", f"{report.get('response_ms')} ms"),
    ])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SEO audit - {escape(business_name)}</title><style>{CSS}</style></head>
<body><main>
<h1>SEO audit: {escape(business_name)}</h1>
<p class="muted">{escape(report.get('url', ''))} &middot; checked on {escape(audit_date)}</p>
<div class="score"><b>{escape(str(report.get('score', 0)))}/100</b>
<div><p><b style="font-size:17px">{counts.get('high', 0)} to fix first, {counts.get('medium', 0)} to fix, {counts.get('low', 0)} nice to fix</b></p>
<p class="muted">This score comes from our own checklist. It is not a Google score.</p></div></div>
<h2>What to improve</h2>
{''.join(items) or '<p>No findings.</p>'}
<h2>What we found on the page</h2>
<table>{facts}</table>
<footer>This audit reads one page (the address above). It checks basic on-page SEO only. It does not
measure Google rankings, keywords, competitors or backlinks.</footer>
</main></body></html>"""
