"""Reads a page's HTML and reports SEO problems in plain language."""
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlsplit

SKIP_TAGS = {"script", "style", "noscript", "template"}
WEIGHTS = {"high": 15, "medium": 7, "low": 3}


class PageParser(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.host = urlsplit(base_url).netloc.lower()
        self.base_url = base_url
        self.lang = self.title = self.canonical = None
        self.meta: dict[str, str] = {}
        self.h1: list[str] = []
        self.h2 = self.images = self.images_no_alt = 0
        self.links_internal = self.links_external = self.words = 0
        self.internal_urls: list[str] = []
        self._skip = 0
        self._capture: str | None = None
        self._buffer: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {key: (value or "") for key, value in attrs}
        if tag == "html":
            self.lang = a.get("lang", "").strip() or None
        elif tag in SKIP_TAGS:
            self._skip += 1
        elif tag in ("title", "h1") and self._capture is None:
            self._capture, self._buffer = tag, []
        elif tag == "h2":
            self.h2 += 1
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key and "content" in a:
                self.meta.setdefault(key, a["content"].strip())
        elif tag == "link" and "canonical" in a.get("rel", "").lower().split():
            self.canonical = a.get("href", "").strip() or None
        elif tag == "img":
            self.images += 1
            if "alt" not in a:  # alt="" is valid for decorative images
                self.images_no_alt += 1
        elif tag == "a" and a.get("href", "").strip():
            href = a["href"].strip()
            if not href.startswith(("#", "mailto:", "tel:", "javascript:")):
                target = urlsplit(urljoin(self.base_url, href))
                if target.netloc.lower() == self.host:
                    self.links_internal += 1
                    if target.scheme in ("http", "https") and len(self.internal_urls) < 500:
                        self.internal_urls.append(urldefrag(target.geturl())[0])
                else:
                    self.links_external += 1

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag == self._capture:
            text = " ".join("".join(self._buffer).split())
            if tag == "title":
                self.title = self.title or text
            else:
                self.h1.append(text)
            self._capture = None

    def handle_data(self, data):
        if self._skip:
            return
        if self._capture:
            self._buffer.append(data)
        if self._capture != "title":
            self.words += len(data.split())


@dataclass
class Page:
    url: str
    status: int
    elapsed_ms: int
    html: str
    has_robots: bool
    has_sitemap: bool


def internal_links(html: str, base_url: str) -> list[str]:
    """Addresses on the same site that the page links to (fragments removed)."""
    parser = PageParser(base_url)
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        pass
    return parser.internal_urls


def analyze(page: Page) -> dict:
    parser = PageParser(page.url)
    try:
        parser.feed(page.html)
        parser.close()
    except Exception:  # broken HTML: report what was read before the break
        pass
    findings: list[dict] = []

    def add(severity, key, message, advice=""):
        findings.append({"id": key, "severity": severity, "message": message, "advice": advice})

    secure = urlsplit(page.url).scheme == "https"
    add("pass" if secure else "high", "https",
        "The site uses HTTPS." if secure else "The site is not served over HTTPS.",
        "" if secure else "Install an SSL certificate and redirect http to https.")
    if page.status >= 400:
        add("high", "status", f"The page answered with error {page.status}.",
            "Search engines will not index a page that returns an error.")
    title = parser.title or ""
    if not title:
        add("high", "title", "The page has no title.", "Add a title of 30 to 60 characters with the main keyword.")
    elif len(title) < 20 or len(title) > 60:
        add("medium", "title", f"The title is {len(title)} characters long.",
            "Aim for 20 to 60 characters. Google cuts off longer titles.")
    else:
        add("pass", "title", f"The title length is good ({len(title)} characters).")
    description = parser.meta.get("description", "")
    if not description:
        add("medium", "description", "The page has no meta description.",
            "Write 70 to 160 characters that make a searcher want to click.")
    elif len(description) < 70 or len(description) > 160:
        add("low", "description", f"The meta description is {len(description)} characters long.",
            "Aim for 70 to 160 characters.")
    else:
        add("pass", "description", "The meta description length is good.")
    if not parser.h1:
        add("medium", "h1", "The page has no main heading (h1).", "Add one h1 that says what the page is about.")
    elif len(parser.h1) > 1:
        add("low", "h1", f"The page has {len(parser.h1)} h1 headings.", "Use one h1 and h2 for sections.")
    else:
        add("pass", "h1", "The page has one h1 heading.")
    if parser.images:
        if parser.images_no_alt:
            share = parser.images_no_alt / parser.images
            add("medium" if share > 0.25 else "low", "image_alt",
                f"{parser.images_no_alt} of {parser.images} images have no alt text.",
                "Describe each image in its alt text. It helps image search and accessibility.")
        else:
            add("pass", "image_alt", "All images have alt text.")
    if "viewport" not in parser.meta:
        add("medium", "viewport", "No mobile viewport tag was found.",
            'Add <meta name="viewport" content="width=device-width, initial-scale=1">.')
    if "noindex" in parser.meta.get("robots", "").lower():
        add("high", "noindex", "The page tells search engines not to index it (noindex).",
            "Remove noindex if this page should appear in search results.")
    if not parser.canonical:
        add("low", "canonical", "No canonical link was found.", "Add a canonical link to avoid duplicate-page issues.")
    if not parser.lang:
        add("low", "lang", "The html tag has no language.", 'Add lang="en" (or your language) to the html tag.')
    if parser.words < 300:
        add("medium", "content", f"The page has only about {parser.words} words.",
            "Pages with very little text rarely rank. Add useful, original content.")
    else:
        add("pass", "content", f"The page has about {parser.words} words.")
    if page.elapsed_ms > 2000:
        add("medium", "speed", f"The page took {page.elapsed_ms} ms to download.",
            "Compress images and use caching or a faster host.")
    else:
        add("pass", "speed", f"The page downloaded in {page.elapsed_ms} ms.")
    if "og:title" not in parser.meta or "og:image" not in parser.meta:
        add("low", "open_graph", "Social sharing tags (og:title, og:image) are incomplete.",
            "Add them so links look good on Facebook and WhatsApp.")
    if not page.has_robots:
        add("low", "robots_txt", "No robots.txt file was found.", "Add /robots.txt.")
    if not page.has_sitemap:
        add("low", "sitemap", "No sitemap was found.", "Add /sitemap.xml and list it in robots.txt.")

    counts = {level: sum(f["severity"] == level for f in findings) for level in ("high", "medium", "low")}
    score = max(0, 100 - sum(WEIGHTS[level] * n for level, n in counts.items()))
    return {
        "url": page.url, "status_code": page.status, "response_ms": page.elapsed_ms, "score": score,
        "counts": counts, "findings": findings,
        "data": {"title": title, "meta_description": description, "h1": parser.h1, "h2_count": parser.h2,
                 "words": parser.words, "images": parser.images, "images_without_alt": parser.images_no_alt,
                 "internal_links": parser.links_internal, "external_links": parser.links_external,
                 "language": parser.lang, "canonical": parser.canonical},
    }


def summarize(report: dict) -> str:
    c = report["counts"]
    lines = [f"SEO audit of {report['url']}: score {report['score']}/100. "
             f"{c['high']} high, {c['medium']} medium, {c['low']} low priority issues."]
    order = {"high": 0, "medium": 1, "low": 2}
    for f in sorted((f for f in report["findings"] if f["severity"] != "pass"),
                    key=lambda f: order[f["severity"]]):
        lines.append(f"- [{f['severity']}] {f['message']} {f['advice']}".rstrip())
    return "\n".join(lines)
