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


def run_agent(task: Task, business: Business, gateway: LlmGateway) -> dict:
    if task.kind == "seo_audit":  # real work, no AI model needed
        return run_seo_audit(business)
    spec = AGENTS[task.agent]
    prompt = (f"{task.title}\n\nBusiness: {business.name}\nWebsite: {business.website_url}\n"
              f"Platform: {business.platform}\nGoals: {business.goals or 'not stated'}\n\n"
              f"Details: {task.description}")
    completion = gateway.complete(spec.system_prompt, prompt)
    return {"text": completion.text, "agent": spec.name}
