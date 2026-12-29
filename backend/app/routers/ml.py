from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.engine.anomalies import detect_business_anomalies
from app.engine.customers import compute_customer_intelligence
from app.engine.forecasting import generate_business_forecast
from app.engine.inventory import compute_inventory_optimization
from app.models import User
from app.security import get_current_user, get_owned_business

router = APIRouter(prefix="/businesses/{business_id}/ml", tags=["ML & Intelligence"])


@router.get("/forecast")
def get_forecast(
    business_id: str,
    target_metric: str = Query("revenue", pattern="^(revenue|quantity|production)$"),
    horizon_days: int = Query(30, ge=7, le=90),
    product: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return generate_business_forecast(
        db, business_id, target_metric=target_metric, horizon_days=horizon_days, product_filter=product
    )


@router.get("/anomalies")
def get_anomalies(
    business_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return detect_business_anomalies(db, business_id)


@router.get("/customers")
def get_customers(
    business_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return compute_customer_intelligence(db, business_id)


@router.get("/inventory")
def get_inventory(
    business_id: str,
    lead_time_days: int = Query(7, ge=1, le=90),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = get_owned_business(business_id, user, db)
    ind = biz.detected_industry or biz.industry or "other"
    return compute_inventory_optimization(db, business_id, industry=ind, default_lead_time_days=lead_time_days)
