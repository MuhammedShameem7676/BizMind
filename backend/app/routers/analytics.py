from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.engine.analytics import compare_two_periods, compute_dashboard_summary, drill_down_records
from app.engine.basket import compute_market_basket, generate_basket_ai_narrative, get_combination_detail
from app.engine.explorer import compute_command_centre, get_dynamic_filters
from app.models import User
from app.security import get_current_user, get_owned_business

router = APIRouter(prefix="/businesses/{business_id}/analytics", tags=["Analytics"])


class CommandCentreRequest(BaseModel):
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    granularity: str = Field(default="daily", pattern="^(daily|weekly|monthly)$")
    filters: Dict[str, List[str]] = Field(default_factory=dict)
    sheet_id: Optional[str] = None


@router.get("/dashboard")
def get_dashboard(
    business_id: str,
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    granularity: str = Query("daily", pattern="^(daily|weekly|monthly)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return compute_dashboard_summary(db, business_id, start_date=start_date, end_date=end_date, granularity=granularity)


@router.get("/filters")
def list_dynamic_filters(
    business_id: str,
    sheet_id: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return get_dynamic_filters(db, business_id, sheet_id=sheet_id)


@router.post("/command-centre")
def get_command_centre(
    business_id: str,
    payload: CommandCentreRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = get_owned_business(business_id, user, db)
    return compute_command_centre(
        db=db,
        business_id=biz.id,
        industry=biz.detected_industry or biz.industry or "other",
        start_date=payload.start_date,
        end_date=payload.end_date,
        granularity=payload.granularity,
        filters=payload.filters,
        sheet_id=payload.sheet_id,
    )


@router.get("/market-basket")
def get_market_basket(
    business_id: str,
    sheet_id: Optional[str] = Query(None),
    min_support: float = Query(0.005, ge=0.001, le=0.5),
    min_confidence: float = Query(0.08, ge=0.01, le=1.0),
    min_lift: float = Query(1.05, ge=0.5, le=10.0),
    category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    max_rules: int = Query(30, ge=4, le=60),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return compute_market_basket(
        db=db,
        business_id=business_id,
        sheet_id=sheet_id,
        min_support=min_support,
        min_confidence=min_confidence,
        min_lift=min_lift,
        category_filter=category,
        search=search,
        max_rules=max_rules,
    )


@router.get("/market-basket/insight")
def get_market_basket_insight(
    business_id: str,
    sheet_id: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return generate_basket_ai_narrative(db, user.id, business_id, sheet_id=sheet_id)


@router.get("/market-basket/detail")
def get_market_basket_detail(
    business_id: str,
    product_a: str = Query(...),
    product_b: str = Query(...),
    sheet_id: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return get_combination_detail(db, business_id, product_a, product_b, sheet_id=sheet_id)


@router.get("/compare")
def compare_periods(
    business_id: str,
    period_a_start: str,
    period_a_end: str,
    period_b_start: str,
    period_b_end: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return compare_two_periods(db, business_id, period_a_start, period_a_end, period_b_start, period_b_end)


@router.get("/drilldown")
def get_drilldown(
    business_id: str,
    filter_type: Optional[str] = Query(None),
    filter_value: Optional[str] = Query(None),
    limit: int = Query(100, ge=5, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return drill_down_records(db, business_id, filter_type=filter_type, filter_value=filter_value, limit=limit)
