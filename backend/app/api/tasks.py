"""Marketing tasks: planning, running, approvals and AI usage."""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import ceo, schemas
from ..deps import DB, AnyMember, Editor, Manager, audit
from ..llm.gateway import month_start, spent_this_month
from ..models import Business, LlmUsage, Organization, Task, TaskStatus
from ..security import seo_limiter, site_audit_limiter
from ..seo import report as report_page

router = APIRouter(prefix="/organizations/{org_id}", tags=["tasks"])


def _business(db: Session, org_id: str, business_id: str) -> Business:
    business = db.scalar(select(Business).where(
        Business.id == business_id, Business.organization_id == org_id))
    if business is None:
        raise HTTPException(404, "Business not found")
    return business


def _task(db: Session, org_id: str, task_id: str) -> Task:
    task = db.scalar(select(Task).where(Task.id == task_id, Task.organization_id == org_id))
    if task is None:
        raise HTTPException(404, "Task not found")
    return task


@router.post("/businesses/{business_id}/plan", status_code=201,
             response_model=list[schemas.TaskOut])
def plan(org_id: str, business_id: str, actor: Editor, db: DB):
    """The CEO creates the starter marketing tasks (existing ones are kept)."""
    business = _business(db, org_id, business_id)
    tasks = ceo.plan_for_business(db, business)
    audit(db, "tasks.planned", actor.user_id, org_id,
          business_id=business_id, created=len(tasks))
    db.commit()
    return tasks


@router.post("/businesses/{business_id}/seo-audit", status_code=201, response_model=schemas.TaskOut)
def seo_audit(org_id: str, business_id: str, actor: Editor, db: DB):
    """Audit the business's website now and return the finished task with the report.

    Needs no AI model. A site that cannot be reached leaves the task pending
    (run it again later); a private or internal address fails at once.
    """
    business = _business(db, org_id, business_id)
    if not seo_limiter.allow(f"seo:{org_id}", 10, 3600):
        raise HTTPException(429, "Too many audits. Please try again in an hour.",
                            {"Retry-After": "3600"})
    task = Task(organization_id=org_id, business_id=business_id, agent="seo", kind="seo_audit",
                title="SEO audit", description=f"Audit of {business.website_url}", priority=1,
                status=TaskStatus.PENDING, requires_approval=False)
    db.add(task)
    audit(db, "seo_audit.requested", actor.user_id, org_id, business_id=business_id)
    db.commit()
    return ceo.run_task(db, org_id, task.id)


@router.post("/businesses/{business_id}/product-descriptions", status_code=201,
             response_model=schemas.TaskOut)
def product_descriptions(org_id: str, business_id: str, data: schemas.ProductDescriptionsIn,
                         actor: Editor, db: DB):
    """Draft descriptions for up to 5 products from the facts you give.

    The result is a DRAFT: it is never published. The task waits in 'awaiting_review'
    until an owner or admin approves it (POST /tasks/{id}/approve) or rejects it.
    If the AI is unavailable the task stays pending; run it again later.
    """
    _business(db, org_id, business_id)
    facts = "\n".join(f"- {p.name}: {p.details}" for p in data.products)
    task = Task(organization_id=org_id, business_id=business_id, agent="content",
                kind="product_descriptions", title="Product descriptions (draft)",
                description=facts, priority=2, status=TaskStatus.PENDING, requires_approval=False)
    db.add(task)
    audit(db, "product_descriptions.requested", actor.user_id, org_id,
          business_id=business_id, products=len(data.products))
    db.commit()
    return ceo.run_task(db, org_id, task.id)


@router.post("/businesses/{business_id}/social-calendar", status_code=201,
             response_model=schemas.TaskOut)
def social_calendar(org_id: str, business_id: str, data: schemas.SocialCalendarIn,
                    actor: Editor, db: DB):
    """Draft a posting plan for 1 to 14 days. Nothing is ever posted.

    You may give up to 5 topics (real facts about your products or shop). The plan
    is a DRAFT: it waits in 'awaiting_review' until an owner or admin approves it.
    """
    _business(db, org_id, business_id)
    lines = [f"Plan {data.days} days of posts for: {data.platform}."]
    if data.topics:
        lines.append("Topics and facts you may use:")
        lines += [f"- {t}" for t in data.topics]
    task = Task(organization_id=org_id, business_id=business_id, agent="social",
                kind="social_calendar", title=f"Social calendar, {data.days} days (draft)",
                description="\n".join(lines), priority=3, status=TaskStatus.PENDING,
                requires_approval=False)
    db.add(task)
    audit(db, "social_calendar.requested", actor.user_id, org_id,
          business_id=business_id, days=data.days)
    db.commit()
    return ceo.run_task(db, org_id, task.id)


@router.post("/businesses/{business_id}/competitor-compare", status_code=201,
             response_model=schemas.TaskOut)
def competitor_compare(org_id: str, business_id: str, data: schemas.CompetitorCompareIn,
                       actor: Editor, db: DB):
    """Compare the business's page with 1 to 3 competitor pages, using real page checks.

    Needs no AI model. The comparison waits in 'awaiting_review' until an owner or admin
    approves it. Each page counts as one audit toward the hourly audit limit.
    """
    _business(db, org_id, business_id)
    urls = list(dict.fromkeys(str(u) for u in data.competitor_urls))
    for _ in range(len(urls) + 1):
        if not seo_limiter.allow(f"seo:{org_id}", 10, 3600):
            raise HTTPException(429, "Too many audits. Please try again in an hour.",
                                {"Retry-After": "3600"})
    task = Task(organization_id=org_id, business_id=business_id, agent="competitor",
                kind="competitor_compare", title="Competitor comparison (draft)",
                description="Competitor pages to compare:\n" + "\n".join(f"- {u}" for u in urls),
                priority=3, status=TaskStatus.PENDING, requires_approval=False)
    db.add(task)
    audit(db, "competitor_compare.requested", actor.user_id, org_id,
          business_id=business_id, competitors=len(urls))
    db.commit()
    return ceo.run_task(db, org_id, task.id)


@router.post("/businesses/{business_id}/ads-proposal", status_code=201,
             response_model=schemas.TaskOut)
def ads_proposal(org_id: str, business_id: str, data: schemas.AdsProposalIn,
                 actor: Editor, db: DB):
    """Draft an advertising proposal. It never spends money or launches anything.

    The proposal waits in 'awaiting_review' until an owner or admin approves it.
    Even when approved, nothing is launched: there is no ad account connection yet.
    """
    _business(db, org_id, business_id)
    daily = round(data.monthly_budget / 30, 2)
    lines = [f"Platform: {data.platform}",
             f"Monthly budget: {data.monthly_budget} {data.currency} "
             f"(about {daily} {data.currency} per day)"]
    if data.goal:
        lines.append(f"Goal: {data.goal}")
    if data.topics:
        lines.append("Products and facts you may use:")
        lines += [f"- {t}" for t in data.topics]
    task = Task(organization_id=org_id, business_id=business_id, agent="ads",
                kind="ads_proposal", title=f"Ads proposal, {data.platform} (draft)",
                description="\n".join(lines), priority=3, status=TaskStatus.PENDING,
                requires_approval=False)
    db.add(task)
    audit(db, "ads_proposal.requested", actor.user_id, org_id, business_id=business_id,
          platform=data.platform, monthly_budget=data.monthly_budget)
    db.commit()
    return ceo.run_task(db, org_id, task.id)


@router.post("/businesses/{business_id}/seo-site-audit", status_code=201,
             response_model=schemas.TaskOut)
def seo_site_audit(org_id: str, business_id: str, data: schemas.SiteAuditIn,
                   actor: Editor, db: DB):
    """Audit the home page and up to 9 more pages of the site (product pages first).

    Needs no AI model. Can take up to a minute for 10 pages. A site that cannot be
    reached leaves the task pending; a private or internal address fails at once.
    """
    business = _business(db, org_id, business_id)
    if not site_audit_limiter.allow(f"site:{org_id}", 3, 3600):
        raise HTTPException(429, "Too many site audits. Please try again in an hour.",
                            {"Retry-After": "3600"})
    task = Task(organization_id=org_id, business_id=business_id, agent="seo",
                kind="seo_site_audit", title=f"SEO site audit, {data.max_pages} pages",
                description=f"Site audit of {business.website_url}, up to {data.max_pages} pages",
                priority=1, status=TaskStatus.PENDING, requires_approval=False)
    db.add(task)
    audit(db, "seo_site_audit.requested", actor.user_id, org_id, business_id=business_id,
          max_pages=data.max_pages)
    db.commit()
    return ceo.run_task(db, org_id, task.id)


@router.post("/businesses/{business_id}/run-pending", response_model=list[schemas.TaskOut])
def run_pending(org_id: str, business_id: str, actor: Editor, db: DB,
                limit: Annotated[int, Query(ge=1, le=50)] = 10):
    """Run runnable tasks, most important first. Tasks awaiting approval are skipped."""
    _business(db, org_id, business_id)
    tasks = ceo.run_pending(db, org_id, business_id, limit)
    audit(db, "tasks.run_pending", actor.user_id, org_id,
          business_id=business_id, ran=len(tasks))
    db.commit()
    return tasks


@router.get("/tasks", response_model=list[schemas.TaskOut])
def list_tasks(org_id: str, _: AnyMember, db: DB, business_id: str | None = None,
               status: TaskStatus | None = None,
               limit: Annotated[int, Query(ge=1, le=200)] = 100,
               offset: Annotated[int, Query(ge=0)] = 0):
    query = select(Task).where(Task.organization_id == org_id)
    if business_id:
        query = query.where(Task.business_id == business_id)
    if status:
        query = query.where(Task.status == status)
    return db.scalars(query.order_by(Task.priority, Task.created_at, Task.id)
                      .limit(limit).offset(offset)).all()


@router.get("/tasks/{task_id}", response_model=schemas.TaskOut)
def get_task(org_id: str, task_id: str, _: AnyMember, db: DB):
    return _task(db, org_id, task_id)


@router.get("/tasks/{task_id}/report", response_class=HTMLResponse)
def seo_report(org_id: str, task_id: str, _: AnyMember, db: DB):
    """A finished SEO audit as a printable page. Save it as .html and open it in a browser."""
    task = _task(db, org_id, task_id)
    result = task.result or {}
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(409, "Only a completed SEO audit has a report")
    business = db.get(Business, task.business_id)
    name = business.name if business else "Website"
    date = (task.finished_at or task.created_at).strftime("%d %B %Y")
    if task.kind == "seo_audit" and result.get("report"):
        page = report_page.render_html(result["report"], name, date)
    elif task.kind == "seo_site_audit" and result.get("site_report"):
        page = report_page.render_site_html(result["site_report"], name, date)
    else:
        raise HTTPException(409, "Only a completed SEO audit has a report")
    return HTMLResponse(page, headers={
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
        "Content-Disposition": 'inline; filename="seo-audit.html"'})


@router.post("/tasks/{task_id}/run", response_model=schemas.TaskOut)
def run_task(org_id: str, task_id: str, actor: Editor, db: DB):
    _task(db, org_id, task_id)
    try:
        task = ceo.run_task(db, org_id, task_id)
    except ceo.NotRunnable:
        db.rollback()
        current = _task(db, org_id, task_id).status
        raise HTTPException(409, f"Task cannot run while it is '{current}'")
    audit(db, "task.run", actor.user_id, org_id, task_id=task_id, status=task.status)
    db.commit()
    return task


def _decide(db: Session, org_id: str, task_id: str, actor_id: str, approve: bool):
    """Approve or reject a task.

    A task waiting for approval BEFORE it runs becomes approved (or rejected).
    A finished draft waiting for review becomes completed (final) or rejected.
    """
    task = _task(db, org_id, task_id)
    before = task.status
    if before == TaskStatus.AWAITING_APPROVAL:
        after = TaskStatus.APPROVED if approve else TaskStatus.REJECTED
    elif before == TaskStatus.AWAITING_REVIEW:
        after = TaskStatus.COMPLETED if approve else TaskStatus.REJECTED
    else:
        raise HTTPException(409, f"Task is '{before}', not awaiting approval")
    values = {"status": after, "approved_by": actor_id, "updated_at": ceo.now()}
    if before == TaskStatus.AWAITING_REVIEW:
        values["finished_at"] = ceo.now()
    changed = db.execute(update(Task).where(
        Task.id == task_id, Task.organization_id == org_id, Task.status == before
    ).values(**values)).rowcount
    if not changed:
        db.rollback()
        current = _task(db, org_id, task_id).status
        raise HTTPException(409, f"Task is '{current}', not awaiting approval")
    audit(db, "task.approved" if approve else "task.rejected", actor_id, org_id, task_id=task_id)
    db.commit()
    return _task(db, org_id, task_id)


@router.post("/tasks/{task_id}/approve", response_model=schemas.TaskOut)
def approve(org_id: str, task_id: str, actor: Manager, db: DB):
    return _decide(db, org_id, task_id, actor.user_id, True)


@router.post("/tasks/{task_id}/reject", response_model=schemas.TaskOut)
def reject(org_id: str, task_id: str, actor: Manager, db: DB):
    return _decide(db, org_id, task_id, actor.user_id, False)


@router.get("/ai-usage", response_model=schemas.UsageOut)
def ai_usage(org_id: str, _: Manager, db: DB):
    """This month's AI calls, tokens and cost, against the budget."""
    org = db.get(Organization, org_id)
    rows = db.execute(
        select(LlmUsage.provider, LlmUsage.model, func.count(), func.sum(LlmUsage.tokens_in),
               func.sum(LlmUsage.tokens_out), func.sum(LlmUsage.cost_micro_usd))
        .where(LlmUsage.organization_id == org_id, LlmUsage.created_at >= month_start())
        .group_by(LlmUsage.provider, LlmUsage.model).order_by(LlmUsage.provider, LlmUsage.model)
    ).all()
    spent = spent_this_month(db, org_id)
    budget = org.monthly_ai_budget_micro_usd
    return schemas.UsageOut(
        month_start=month_start(), budget_usd=budget / 1e6, spent_usd=spent / 1e6,
        remaining_usd=max(budget - spent, 0) / 1e6,
        by_model=[schemas.UsageLine(provider=p, model=m, calls=int(c), tokens_in=int(i),
                                    tokens_out=int(o), cost_usd=int(cost) / 1e6) for p, m, c, i, o, cost in rows])


@router.put("/ai-budget", response_model=schemas.UsageOut)
def set_budget(org_id: str, data: schemas.BudgetIn, actor: Manager, db: DB):
    """Set the monthly AI spending limit. 0 switches AI off."""
    org = db.get(Organization, org_id)
    org.monthly_ai_budget_micro_usd = round(data.monthly_budget_usd * 1e6)
    audit(db, "ai_budget.set", actor.user_id, org_id, monthly_budget_usd=data.monthly_budget_usd)
    db.commit()
    return ai_usage(org_id, actor, db)
