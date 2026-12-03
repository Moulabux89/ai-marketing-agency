"""The single door every agent uses to reach an AI model.

It enforces the monthly budget, tries fallback models in order, counts tokens
and records the cost of every call.
"""
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import LlmUsage, Organization
from .providers import (PROVIDERS, AllProvidersFailed, BudgetExceeded, Completion,
                        LlmError, cost_micro_usd)


def month_start() -> datetime:
    today = datetime.now(timezone.utc)
    return today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def spent_this_month(db: Session, org_id: str) -> int:
    total = db.scalar(select(func.coalesce(func.sum(LlmUsage.cost_micro_usd), 0)).where(
        LlmUsage.organization_id == org_id, LlmUsage.created_at >= month_start()))
    return int(total or 0)  # PostgreSQL returns Decimal for SUM, SQLite returns int


def parse_chain(value: str) -> list[tuple[str, str]]:
    chain = []
    for item in value.split(","):
        provider, _, model = item.strip().partition("/")
        if provider and model:
            chain.append((provider, model))
    return chain


class LlmGateway:
    def __init__(self, db: Session, org_id: str, business_id: str | None = None,
                 task_id: str | None = None):
        self.db, self.org_id = db, org_id
        self.business_id, self.task_id = business_id, task_id

    def complete(self, system: str, prompt: str) -> Completion:
        org = self.db.get(Organization, self.org_id)
        # Soft limit: a call that starts below the limit may end slightly above it.
        if spent_this_month(self.db, self.org_id) >= org.monthly_ai_budget_micro_usd:
            raise BudgetExceeded("Monthly AI budget reached")
        errors = []
        for provider_name, model in parse_chain(get_settings().llm_chain):
            provider = PROVIDERS.get(provider_name)
            if provider is None:
                errors.append(f"{provider_name}: unknown provider")
                continue
            try:
                result = provider.complete(model, system, prompt)
                cost = cost_micro_usd(provider_name, model, result.tokens_in, result.tokens_out)
            except LlmError as error:
                errors.append(f"{provider_name}/{model}: {error}")
                continue
            self.db.add(LlmUsage(
                organization_id=self.org_id, business_id=self.business_id,
                task_id=self.task_id, provider=provider_name, model=model,
                tokens_in=result.tokens_in, tokens_out=result.tokens_out,
                cost_micro_usd=cost))
            self.db.commit()  # keep the cost record even if the task fails later
            return result
        raise AllProvidersFailed("; ".join(errors) or "No AI provider configured")
