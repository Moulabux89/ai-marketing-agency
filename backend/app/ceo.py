"""The Autonomous Marketing CEO: plans tasks, hands them to agents, retries
failures and respects approvals and budgets.

Planning is rule-based for now (a fixed starter plan). Letting the AI model
write the plan comes after real providers are connected.
"""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from .agents.registry import AGENTS, run_agent
from .llm.gateway import LlmGateway
from .llm.providers import BudgetExceeded, LlmError
from .seo.fetcher import BlockedUrl, FetchError
from .models import Business, Task, TaskStatus

log = logging.getLogger(__name__)

# (agent, title, description, priority, kind) - priority 1 is most important.
# kind names a real tool the task uses instead of an AI model (None = AI model).
STARTER_PLAN = [
    ("seo", "Run an SEO audit", "Check the website's titles, descriptions, headings and technical basics.", 1, "seo_audit"),
    ("seo", "Keyword research", "Find keywords buyers use to search for these products.", 2, None),
    ("content", "Improve product descriptions", "Propose better product descriptions.", 2, None),
    ("social", "Create a 2-week social content calendar", "Facebook and Instagram post ideas.", 2, None),
    ("ads", "Draft an ad campaign proposal", "Proposal only. No money is spent.", 2, None),
    ("competitor", "Competitor overview", "Summarise public information about competitors.", 3, None),
    ("acquisition", "Draft lead follow-up templates", "Short messages for new leads.", 3, None),
    ("analytics", "Define the reporting baseline", "Which numbers to track every week.", 3, None),
    ("growth", "Review the plan against the goals", "Check the plan supports the stated goals.", 3, None),
]
RUNNABLE = (TaskStatus.PENDING, TaskStatus.APPROVED)
# Tasks whose result is a draft: a person must approve it before it counts as final.
REVIEW_KINDS = ("product_descriptions", "social_calendar", "competitor_compare",
                "ads_proposal")
DEAD_ENDS = (TaskStatus.FAILED, TaskStatus.REJECTED)
# A task that has been 'running' this long was left behind by a crashed or restarted
# server (the slowest allowed attempt takes about 5 minutes), so it may run again.
STALE_AFTER = timedelta(minutes=10)


def now() -> datetime:
    return datetime.now(timezone.utc)


def claimable():
    """Tasks that may start now: waiting ones, and ones stuck in 'running' for too long."""
    return or_(Task.status.in_(RUNNABLE),
               and_(Task.status == TaskStatus.RUNNING, Task.updated_at < now() - STALE_AFTER))


def plan_for_business(db: Session, business: Business) -> list[Task]:
    """Create the starter tasks that do not exist yet. Safe to call twice."""
    existing = set(db.scalars(select(Task.title).where(
        Task.business_id == business.id, Task.status.not_in(DEAD_ENDS))))
    created = []
    for agent, title, description, priority, kind in STARTER_PLAN:
        if title in existing:
            continue
        needs_approval = AGENTS[agent].requires_approval
        task = Task(organization_id=business.organization_id, business_id=business.id,
                    agent=agent, kind=kind, title=title, description=description, priority=priority,
                    requires_approval=needs_approval,
                    status=TaskStatus.AWAITING_APPROVAL if needs_approval else TaskStatus.PENDING)
        db.add(task)
        created.append(task)
    return created


class NotRunnable(Exception):
    pass


def run_task(db: Session, org_id: str, task_id: str) -> Task:
    """One attempt at one task. Claiming the task first means two workers can
    never run the same task twice."""
    claimed = db.execute(
        update(Task)
        .where(Task.id == task_id, Task.organization_id == org_id, claimable())
        .values(status=TaskStatus.RUNNING, attempts=Task.attempts + 1, error=None, updated_at=now())
    ).rowcount
    db.commit()
    if not claimed:
        raise NotRunnable
    task = db.get(Task, task_id)
    business = db.get(Business, task.business_id)
    back_to = TaskStatus.APPROVED if task.requires_approval else TaskStatus.PENDING
    try:
        result = run_agent(task, business, LlmGateway(db, org_id, business.id, task.id))
    except BudgetExceeded as error:  # not the task's fault: put it back untouched
        task.status, task.attempts, task.error = back_to, task.attempts - 1, str(error)
    except BlockedUrl as error:  # the address itself is not allowed: retrying cannot help
        task.status, task.error, task.finished_at = TaskStatus.FAILED, str(error), now()
    except (LlmError, FetchError) as error:  # temporary failure: retry until attempts run out
        task.error = str(error)[:1000]
        if task.attempts >= task.max_attempts:
            task.status, task.finished_at = TaskStatus.FAILED, now()
        else:
            task.status = back_to
    except Exception:  # a bug; keep details in the server log, not in the API
        log.exception("Task %s crashed", task_id)
        task.status, task.error, task.finished_at = TaskStatus.FAILED, "Internal error", now()
    else:
        task.result = result
        if task.kind in REVIEW_KINDS:
            task.status = TaskStatus.AWAITING_REVIEW
        else:
            task.status, task.finished_at = TaskStatus.COMPLETED, now()
    task.updated_at = now()
    db.commit()
    return task


def run_pending(db: Session, org_id: str, business_id: str, limit: int) -> list[Task]:
    """Run the most important runnable tasks, retrying each until it finishes.
    Stops early when the AI budget is used up."""
    ids = db.scalars(select(Task.id).where(
        Task.organization_id == org_id, Task.business_id == business_id,
        claimable()).order_by(Task.priority, Task.created_at, Task.id).limit(limit)).all()
    results = []
    for task_id in ids:
        while True:
            try:
                task = run_task(db, org_id, task_id)
            except NotRunnable:
                break
            if task.status not in RUNNABLE:
                results.append(task)
                break
            if task.error == "Monthly AI budget reached":
                results.append(task)
                return results
    return results
