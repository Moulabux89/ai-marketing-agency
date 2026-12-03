"""Team members and audit history of one organization."""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .. import schemas
from ..deps import DB, AnyMember, Manager, audit
from ..models import AuditLog, Membership, Organization, Role, User

router = APIRouter(prefix="/organizations/{org_id}", tags=["organizations"])


@router.get("/members", response_model=list[schemas.MemberOut])
def list_members(org_id: str, _: AnyMember, db: DB):
    rows = db.execute(
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == org_id)
        .order_by(User.email)
    ).all()
    return [schemas.MemberOut(user_id=u.id, email=u.email, full_name=u.full_name, role=r)
            for u, r in rows]


@router.post("/members", status_code=201, response_model=schemas.MemberOut)
def add_member(org_id: str, data: schemas.MemberIn, actor: Manager, db: DB):
    """Add an already registered user to this organization."""
    if actor.role != Role.OWNER and data.role in (Role.OWNER, Role.ADMIN):
        raise HTTPException(403, "Only an owner can grant owner or admin roles")
    user = db.scalar(select(User).where(User.email == data.email))
    if user is None:
        raise HTTPException(404, "No registered user has this email")
    db.add(Membership(organization_id=org_id, user_id=user.id, role=data.role))
    audit(db, "member.added", actor.user_id, org_id, member_id=user.id, role=data.role)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This user is already a member")
    return schemas.MemberOut(user_id=user.id, email=user.email,
                             full_name=user.full_name, role=data.role)


@router.delete("/members/{user_id}", status_code=204)
def remove_member(org_id: str, user_id: str, actor: Manager, db: DB):
    # Lock the organization row so two owners cannot remove each other at once.
    db.execute(select(Organization.id).where(Organization.id == org_id).with_for_update())
    # Re-read the actor: their access may have changed while waiting for the lock.
    db.refresh(actor)
    target = db.get(Membership, (org_id, user_id))
    if target is None:
        raise HTTPException(404, "Member not found")
    if actor.role != Role.OWNER and target.role in (Role.OWNER, Role.ADMIN):
        raise HTTPException(403, "Only an owner can remove an owner or admin")
    if target.role == Role.OWNER:
        owners = db.scalar(select(func.count()).select_from(Membership).where(
            Membership.organization_id == org_id, Membership.role == Role.OWNER))
        if owners <= 1:
            raise HTTPException(409, "An organization must keep at least one owner")
    db.delete(target)
    audit(db, "member.removed", actor.user_id, org_id, member_id=user_id)
    db.commit()


@router.get("/audit-logs", response_model=list[schemas.AuditOut])
def audit_logs(org_id: str, _: Manager, db: DB,
               limit: Annotated[int, Query(ge=1, le=200)] = 50,
               offset: Annotated[int, Query(ge=0)] = 0):
    return db.scalars(
        select(AuditLog).where(AuditLog.organization_id == org_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id)
        .limit(limit).offset(offset)
    ).all()
