from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.engine.impact import compute_business_impact_and_roadmap
from app.models import User
from app.security import get_current_user, get_owned_business

router = APIRouter(prefix="/businesses/{business_id}/impact", tags=["Business Impact & ROI"])


@router.get("")
def get_business_impact(
    business_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = get_owned_business(business_id, user, db)
    return compute_business_impact_and_roadmap(
        db=db,
        business_id=biz.id,
        business_name=biz.name,
        industry=biz.detected_industry or biz.industry or "other",
        currency=biz.currency or "INR",
    )
