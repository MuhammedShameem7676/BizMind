from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.ai.insights_llm import synthesize_insights_with_llm
from app.database import get_db
from app.engine.analytics import compute_dashboard_summary
from app.engine.insights import generate_grounded_insights
from app.models import InsightCache, User
from app.security import get_current_user, get_owned_business

router = APIRouter(prefix="/businesses/{business_id}/insights", tags=["AI Insights"])


@router.get("")
def get_insights(
    business_id: str,
    use_ai: bool = Query(True, description="Synthesize insights with configured LLM API"),
    force_refresh: bool = Query(False, description="Bypass short-lived cache and re-run LLM"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = get_owned_business(business_id, user, db)
    ind = biz.detected_industry or biz.industry or "other"

    base = generate_grounded_insights(db, business_id, industry=ind)
    if not base.get("has_data"):
        return {
            **base,
            "ai_mode": "no_data",
            "ai_status": "idle",
            "provider": None,
            "model": None,
            "executive_summary": None,
            "ai_error": None,
        }

    if not use_ai:
        return {
            **base,
            "ai_mode": "statistical_only",
            "ai_status": "disabled_by_user",
            "provider": None,
            "model": None,
            "executive_summary": None,
            "ai_error": None,
        }

    # Short-lived cache (10 min) for LLM-synthesized insights to avoid burning quota on navigation
    if not force_refresh:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=10)
        cached = (
            db.query(InsightCache)
            .filter(
                InsightCache.business_id == biz.id,
                InsightCache.insight_type == "llm_synthesized",
                InsightCache.created_at >= cutoff,
            )
            .order_by(InsightCache.created_at.desc())
            .first()
        )
        if cached and cached.payload_json.get("ai_status") == "ok":
            return {
                **cached.payload_json,
                "cached": True,
            }

    dash = compute_dashboard_summary(db, business_id, granularity="monthly")
    ai_res = synthesize_insights_with_llm(
        db=db,
        user_id=user.id,
        business_id=biz.id,
        business_name=biz.name,
        industry=ind,
        currency=biz.currency,
        period=base.get("period", "Full uploaded dataset"),
        base_insights=base.get("insights", []),
        kpis=dash.get("kpis", {}),
        sources=base.get("provenance", {}).get("sources", []),
    )

    payload = {
        "has_data": True,
        "count": len(ai_res["insights"]),
        "period": base.get("period"),
        "provenance": base.get("provenance", {}),
        "cached": False,
        **ai_res,
    }

    if ai_res.get("ai_status") == "ok":
        db.add(InsightCache(business_id=biz.id, insight_type="llm_synthesized", payload_json=payload))
        db.commit()

    return payload
