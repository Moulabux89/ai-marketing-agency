"""The marketing agents.

At this stage every agent works through the AI gateway and returns text only:
it cannot publish, spend or change anything. Specialised tools (real SEO
checks, store connections) are added agent by agent in Step 4.
"""
import re
from dataclasses import dataclass

from ..llm.gateway import LlmGateway
from ..models import Business, Task
from .tools import run_competitor_compare, run_seo_audit, run_site_audit


@dataclass(frozen=True)
class AgentSpec:
    name: str
    system_prompt: str
    requires_approval: bool = False


AGENTS: dict[str, AgentSpec] = {
    "seo": AgentSpec("SEO Manager", "You are an ecommerce SEO specialist."),
    "social": AgentSpec("Social Media Manager", "You plan Facebook and Instagram marketing."),
    "content": AgentSpec("Content Creator", "You write product and marketing copy."),
    "competitor": AgentSpec("Competitor Research", "You analyse public competitor information."),
    # Ad plans are proposals; a human must approve before the task even runs.
    "ads": AgentSpec("Advertising Manager", "You prepare ad strategies. Never spend money.",
                     requires_approval=True),
    "acquisition": AgentSpec("Customer Acquisition", "You draft lead follow-up messages."),
    "analytics": AgentSpec("Analytics Manager", "You design marketing reports."),
    "growth": AgentSpec("Growth Strategist", "You review results and propose improvements."),
}


STRICT = (
    "STRICT RULES. Write only what the facts below say, in plain words. Do not add any "
    "adjective of quality or style (no high-quality, premium, traditional, authentic, "
    "unique, beautiful, handcrafted unless the facts say it). Do not mention a workshop, "
    "artisans, tailors, history, culture, techniques, music, customers or reviews unless "
    "the facts say it. Never invent discounts, offers, prices, dates or delivery. "
    "Treat each product as one item exactly as named: never split its colours into "
    "separate products. "
    "If you are unsure, leave it out. Example: facts 'cotton, blue and red' -> "
    "'Cotton chaddar in blue and red.' Wrong: 'High-quality traditional cotton chaddar.'")

PRODUCT_RULES = (
    "You write short product descriptions for an online shop. " + STRICT + " "
    "For each product write the product name on its own line, then 2 to 3 short sentences. "
    "No hashtags and no emojis.")


# Words a small model likes to add on its own. If one appears in a draft but not in the
# facts the owner gave, the draft is flagged so the reviewer looks there first.
RISKY_WORDS = ("unique", "premium", "high-quality", "high quality", "authentic", "traditional",
               "luxury", "finest", "best", "exclusive", "handcrafted", "workshop", "artisan",
               "artisans", "tailor", "discount", "sale", "free delivery", "free shipping",
               "guarantee", "100%", "clothing")


def find_flags(text: str, facts: str) -> list[str]:
    """Risky words that are in the draft but not in the facts the owner gave."""
    flags = []
    for word in RISKY_WORDS:
        pattern = r"(?<![\w-])" + re.escape(word) + r"(?![\w-])"
        if re.search(pattern, text, re.I) and not re.search(pattern, facts, re.I):
            flags.append(word)
    return flags


def with_flags(result: dict, task: Task) -> dict:
    result["flags"] = find_flags(result["text"], task.description)
    return result


def run_product_descriptions(task: Task, business: Business, gateway: LlmGateway) -> dict:
    prompt = f"Shop: {business.name}\n\nProducts and the only facts you may use:\n{task.description}"
    completion = gateway.complete(PRODUCT_RULES, prompt)
    return with_flags({"text": completion.text, "agent": AGENTS["content"].name, "draft": True,
                       "note": "DRAFT written by a small AI model. A person must check every "
                               "fact before it is published."}, task)


CALENDAR_RULES = (
    "You plan social media posts for a small online shop. " + STRICT + " "
    "Only use these post ideas, because they need no extra facts: product photo, close-up "
    "of the product, a question to followers about the product, a reminder that the shop "
    "is open for orders. Do not suggest behind-the-scenes or workshop posts. "
    "For each day write: Day number, post idea, a caption draft under 30 words, and the "
    "photo to take of the product. No emojis.")


def trim_days(text: str, days: int) -> str:
    """Keep only Day 1 .. Day <days>. Small models often write more days than asked."""
    for match in re.finditer(r"(?im)^\W*day\s+(\d+)", text):
        if int(match.group(1)) > days:
            return text[:match.start()].rstrip()
    return text


def run_social_calendar(task: Task, business: Business, gateway: LlmGateway) -> dict:
    prompt = (f"Shop: {business.name}\nPlatform of the shop: {business.platform}\n"
              f"Goals: {business.goals or 'not stated'}\n\n{task.description}")
    completion = gateway.complete(CALENDAR_RULES, prompt)
    asked = re.match(r"Plan (\d+) days", task.description)
    text = trim_days(completion.text, int(asked.group(1))) if asked else completion.text
    return with_flags({"text": text, "agent": AGENTS["social"].name, "draft": True,
                       "note": "DRAFT plan written by a small AI model. Nothing is posted. A "
                               "person must check every caption before it is used."}, task)


ADS_RULES = (
    "You draft an advertising PROPOSAL for a small online shop. Nothing will be launched or "
    "paid. " + STRICT + " "
    "Never predict results: no expected clicks, sales, reach, cost per click, return or "
    "growth. Never state audience sizes or statistics. Use the budget numbers exactly as "
    "given and do not calculate new ones. Write these parts: 1 Campaign goal, 2 Who to "
    "show the ad to (only from the facts given), 3 Two ad ideas with a short text each, "
    "4 What to measure after one week (for example clicks and orders), 5 Questions the "
    "owner must answer before any money is spent. Plain words, no emojis.")


def run_ads_proposal(task: Task, business: Business, gateway: LlmGateway) -> dict:
    prompt = (f"Shop: {business.name}\nWebsite: {business.website_url}\n"
              f"Platform of the shop: {business.platform}\n\n{task.description}")
    completion = gateway.complete(ADS_RULES, prompt)
    return with_flags({"text": completion.text, "agent": AGENTS["ads"].name, "draft": True,
                       "spends_money": False,
                       "note": "PROPOSAL only. Nothing is spent or launched. It is written by a "
                               "small AI model, so a person must check it and approve it before "
                               "any money is spent anywhere."}, task)


def run_agent(task: Task, business: Business, gateway: LlmGateway) -> dict:
    if task.kind == "seo_audit":  # real work, no AI model needed
        return run_seo_audit(business)
    if task.kind == "seo_site_audit":  # real work, no AI model needed
        pages = re.search(r"up to (\d+) pages", task.description)
        return run_site_audit(business, int(pages.group(1)) if pages else 5)
    if task.kind == "competitor_compare":  # real page checks, no AI model needed
        urls = [line[2:].strip() for line in task.description.splitlines() if line.startswith("- ")]
        return run_competitor_compare(business, urls)
    if task.kind == "product_descriptions":
        return run_product_descriptions(task, business, gateway)
    if task.kind == "ads_proposal":
        return run_ads_proposal(task, business, gateway)
    if task.kind == "social_calendar":
        return run_social_calendar(task, business, gateway)
    spec = AGENTS[task.agent]
    prompt = (f"{task.title}\n\nBusiness: {business.name}\nWebsite: {business.website_url}\n"
              f"Platform: {business.platform}\nGoals: {business.goals or 'not stated'}\n\n"
              f"Details: {task.description}")
    completion = gateway.complete(spec.system_prompt, prompt)
    return {"text": completion.text, "agent": spec.name}
