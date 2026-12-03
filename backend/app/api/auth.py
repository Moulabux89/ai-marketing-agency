from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .. import schemas
from ..config import get_settings
from ..deps import DB, CurrentUser, audit
from ..models import Membership, Organization, Role, User
from ..security import (DUMMY_HASH, create_token, hash_password, login_limiter,
                        verify_password)

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/register", status_code=201, response_model=schemas.TokenOut)
def register(data: schemas.RegisterIn, db: DB):
    """Create a user plus their own organization (tenant)."""
    user = User(email=data.email, full_name=data.full_name,
                password_hash=hash_password(data.password))
    org = Organization(name=data.organization_name)
    db.add_all([user, org])
    try:
        db.flush()  # the unique email rule is enforced here
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This email is already registered")
    db.add(Membership(organization_id=org.id, user_id=user.id, role=Role.OWNER))
    audit(db, "user.registered", user.id, org.id)
    db.commit()
    return schemas.TokenOut(access_token=create_token(user.id))


@router.post("/login", response_model=schemas.TokenOut)
def login(data: schemas.LoginIn, request: Request, db: DB):
    settings = get_settings()
    ip = request.client.host if request.client else "unknown"
    key = f"{ip}:{data.email}"
    if not login_limiter.allow(key, settings.login_max_attempts, settings.login_window_seconds):
        raise HTTPException(429, "Too many login attempts. Please wait and try again.",
                            {"Retry-After": str(settings.login_window_seconds)})
    user = db.scalar(select(User).where(User.email == data.email))
    valid = verify_password(data.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not valid:
        audit(db, "user.login_failed", user.id if user else None)
        db.commit()
        raise HTTPException(401, "Incorrect email or password")
    login_limiter.reset(key)
    audit(db, "user.login", user.id)
    db.commit()
    return schemas.TokenOut(access_token=create_token(user.id))


@router.get("/me", response_model=schemas.MeOut)
def me(user: CurrentUser, db: DB):
    rows = db.execute(
        select(Organization, Membership.role)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Organization.created_at)
    ).all()
    return schemas.MeOut(
        id=user.id, email=user.email, full_name=user.full_name,
        organizations=[schemas.OrganizationOut(id=o.id, name=o.name, role=r) for o, r in rows],
    )
