"""Shared checks that run before an endpoint: who are you, and may you do this?"""
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .db import get_db
from .models import AuditLog, Membership, Role, User
from .security import read_token

DB = Annotated[Session, Depends(get_db)]
_bearer = HTTPBearer(auto_error=False)


def current_user(
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    user_id = read_token(credentials.credentials) if credentials else None
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(401, "Not authenticated", {"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_role(*roles: Role):
    """Allow only members of the organization in the URL who hold one of `roles`."""

    def check(org_id: str, user: CurrentUser, db: DB) -> Membership:
        membership = db.get(Membership, (org_id, user.id))
        if membership is None:
            # 404, not 403: outsiders must not learn that this tenant exists.
            raise HTTPException(404, "Organization not found")
        if membership.role not in roles:
            raise HTTPException(403, "Your role does not allow this action")
        return membership

    return check


AnyMember = Annotated[Membership, Depends(require_role(*Role))]
Editor = Annotated[Membership, Depends(require_role(Role.OWNER, Role.ADMIN, Role.MEMBER))]
Manager = Annotated[Membership, Depends(require_role(Role.OWNER, Role.ADMIN))]


def audit(db: Session, action: str, user_id: str | None = None,
          organization_id: str | None = None, **details) -> None:
    """Add an audit entry; it is saved together with the caller's commit."""
    db.add(AuditLog(action=action, user_id=user_id,
                    organization_id=organization_id, details=details))
