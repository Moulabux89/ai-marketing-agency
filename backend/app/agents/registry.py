"""The marketing agents.

At this stage every agent works through the AI gateway and returns text only:
it cannot publish, spend or change anything. Specialised tools (real SEO
checks, store connections) are added agent by agent in Step 4.
"""
from dataclasses import dataclass

from ..llm.gateway import LlmGateway
from ..models import Business, Task
from .tools import run_seo_audit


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


PRODUCT_RULES = (
    "You write short product descriptions for an online shop. Use ONLY the facts the owner "
    "gives for each product. Never invent materials, sizes, colours, origin, prices, "
    "discounts, delivery promises or reviews. If a fact is missing, leave it out. "
    "For each product write the product name on its own line, then 2 to 3 plain sentences. "
    "No hashtags and no emojis.")


def run_product_descriptions(task: Task, business: Business, gateway: LlmGateway) -> dict:
    prompt = f"Shop: {business.name}\n\nProducts and the only facts you may use:\n{task.description}"
    completion = gateway.complete(PRODUCT_RULES, prompt)
    return {"text": completion.text, "agent": AGENTS["content"].name, "draft": True,
            "note": "DRAFT written by a small AI model. A person must check every fact "
                    "before it is published."}


def run_agent(task: Task, business: Business, gateway: LlmGateway) -> dict:
    if task.kind == "seo_audit":  # real work, no AI model needed
        return run_seo_audit(business)
    if task.kind == "product_descriptions":
        return run_product_descriptions(task, business, gateway)
    spec = AGENTS[task.agent]
    prompt = (f"{task.title}\n\nBusiness: {business.name}\nWebsite: {business.website_url}\n"
              f"Platform: {business.platform}\nGoals: {business.goals or 'not stated'}\n\n"
              f"Details: {task.description}")
    completion = gateway.complete(spec.system_prompt, prompt)
    return {"text": completion.text, "agent": spec.name}
