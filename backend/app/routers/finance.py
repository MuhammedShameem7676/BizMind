from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.engine.financial import compute_financial_intelligence, simulate_scenario
from app.models import Scenario, User
from app.schemas import ScenarioOut, ScenarioRequest
from app.security import get_current_user, get_owned_business

router = APIRouter(prefix="/businesses/{business_id}/finance", tags=["Financial Intelligence"])


@router.get("")
def get_financials(
    business_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    return compute_financial_intelligence(db, business_id)


@router.post("/simulate")
def run_simulation(
    business_id: str,
    payload: ScenarioRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    result = simulate_scenario(
        db=db,
        business_id=business_id,
        price_change_pct=payload.price_change_pct,
        cost_change_pct=payload.cost_change_pct,
        volume_change_pct=payload.volume_change_pct,
        expense_change_pct=payload.expense_change_pct,
        employee_cost_change_pct=payload.employee_cost_change_pct,
        inventory_change_pct=payload.inventory_change_pct,
    )
    if payload.save and result.get("available"):
        sc = Scenario(
            business_id=business_id,
            name=payload.name.strip() or "Untitled Scenario",
            description=payload.description,
            assumptions_json=result["assumptions"],
            baseline_json=result["baseline"],
            projected_json=result["projected"],
        )
        db.add(sc)
        db.commit()
        db.refresh(sc)
        result["saved_id"] = sc.id
    return result


@router.get("/scenarios", response_model=List[ScenarioOut])
def list_scenarios(
    business_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    rows = db.query(Scenario).filter(Scenario.business_id == business_id).order_by(Scenario.created_at.desc()).all()
    return [ScenarioOut.model_validate(r) for r in rows]


@router.delete("/scenarios/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_scenario(
    business_id: str,
    scenario_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    sc = db.query(Scenario).filter(Scenario.id == scenario_id, Scenario.business_id == business_id).first()
    if not sc:
        raise HTTPException(status_code=404, detail="Scenario not found.")
    db.delete(sc)
    db.commit()
    return None
