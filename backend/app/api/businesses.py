"""Business profiles and their website connection details."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import DB, AnyMember, Editor, Manager, audit
from ..models import Business

router = APIRouter(prefix="/organizations/{org_id}/businesses", tags=["businesses"])


def _find(db: Session, org_id: str, business_id: str) -> Business:
    # Always filter by BOTH ids, so another tenant's business can never match.
    business = db.scalar(select(Business).where(
        Business.id == business_id, Business.organization_id == org_id))
    if business is None:
        raise HTTPException(404, "Business not found")
    return business


@router.post("", status_code=201, response_model=schemas.BusinessOut)
def create_business(org_id: str, data: schemas.BusinessIn, actor: Editor, db: DB):
    business = Business(organization_id=org_id, **data.model_dump(mode="json"))
    db.add(business)
    db.flush()
    audit(db, "business.created", actor.user_id, org_id, business_id=business.id)
    db.commit()
    return business


@router.get("", response_model=list[schemas.BusinessOut])
def list_businesses(org_id: str, _: AnyMember, db: DB):
    return db.scalars(select(Business).where(Business.organization_id == org_id)
                      .order_by(Business.created_at, Business.id)).all()


@router.get("/{business_id}", response_model=schemas.BusinessOut)
def get_business(org_id: str, business_id: str, _: AnyMember, db: DB):
    return _find(db, org_id, business_id)


@router.patch("/{business_id}", response_model=schemas.BusinessOut)
def update_business(org_id: str, business_id: str, data: schemas.BusinessUpdate,
                    actor: Editor, db: DB):
    business = _find(db, org_id, business_id)
    changes = data.model_dump(mode="json", exclude_unset=True)
    for field, value in changes.items():
        setattr(business, field, value)
    audit(db, "business.updated", actor.user_id, org_id,
          business_id=business_id, fields=sorted(changes))
    db.commit()
    return business


@router.delete("/{business_id}", status_code=204)
def delete_business(org_id: str, business_id: str, actor: Manager, db: DB):
    db.delete(_find(db, org_id, business_id))
    audit(db, "business.deleted", actor.user_id, org_id, business_id=business_id)
    db.commit()
