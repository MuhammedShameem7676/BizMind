from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.demo.generator import seed_demo_businesses_for_user
from app.engine.analytics import load_business_frames, normalize_sales_df, get_primary_sales_frame
from app.engine.industry import INDUSTRY_PROFILES, compute_available_modules, detect_industry_from_data
from app.models import Business, Dataset, User
from app.schemas import BusinessCreate, BusinessOut, BusinessUpdate
from app.security import get_current_user, get_owned_business

router = APIRouter(prefix="/businesses", tags=["Businesses"])


def _to_out(biz: Business) -> BusinessOut:
    ds_count = len(biz.datasets)
    sh_count = sum(len(d.sheets) for d in biz.datasets)
    return BusinessOut(
        id=biz.id,
        name=biz.name,
        industry=biz.industry,
        detected_industry=biz.detected_industry,
        currency=biz.currency,
        description=biz.description,
        is_synthetic_demo=biz.is_synthetic_demo,
        dataset_count=ds_count,
        sheet_count=sh_count,
        created_at=biz.created_at,
    )


@router.get("", response_model=List[BusinessOut])
def list_businesses(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Business).filter(Business.owner_id == user.id).order_by(Business.created_at.desc()).all()
    return [_to_out(b) for b in rows]


@router.post("", response_model=BusinessOut, status_code=status.HTTP_201_CREATED)
def create_business(payload: BusinessCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    biz = Business(
        owner_id=user.id,
        name=payload.name.strip(),
        industry=payload.industry,
        detected_industry=payload.industry if payload.industry != "auto" else None,
        currency=payload.currency.upper(),
        description=payload.description,
        is_synthetic_demo=False,
    )
    db.add(biz)
    db.commit()
    db.refresh(biz)
    return _to_out(biz)


@router.post("/seed-demos", response_model=List[BusinessOut])
def seed_demos_for_current_user(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    created = seed_demo_businesses_for_user(db, user.id)
    return [_to_out(b) for b in created]


@router.get("/{business_id}", response_model=BusinessOut)
def get_business(business_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _to_out(get_owned_business(business_id, user, db))


@router.patch("/{business_id}", response_model=BusinessOut)
def update_business(business_id: str, payload: BusinessUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    biz = get_owned_business(business_id, user, db)
    if payload.name is not None:
        biz.name = payload.name.strip()
    if payload.industry is not None:
        biz.industry = payload.industry
        if payload.industry != "auto":
            biz.detected_industry = payload.industry
    if payload.currency is not None:
        biz.currency = payload.currency.upper()
    if payload.description is not None:
        biz.description = payload.description
    db.commit()
    db.refresh(biz)
    return _to_out(biz)


@router.delete("/{business_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_business(business_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    biz = get_owned_business(business_id, user, db)
    db.delete(biz)
    db.commit()
    return None


@router.get("/{business_id}/modules")
def get_business_modules(business_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    biz = get_owned_business(business_id, user, db)
    frames = load_business_frames(db, biz.id)

    all_concepts: set[str] = set()
    sheet_cats: set[str] = set()
    sheet_names: List[str] = []
    samples: List[str] = []
    total_rows = 0

    for f in frames:
        all_concepts.update(f.concept_map.keys())
        sheet_cats.add(f.category)
        sheet_names.append(f.sheet_name)
        total_rows += len(f.df)
        for col in ("product", "product_category"):
            if col in f.concept_map:
                samples.extend(f.df[f.concept_map[col]].dropna().astype(str).head(25).tolist())

    detected = detect_industry_from_data(biz.name, biz.industry, all_concepts, sheet_names, samples)
    if biz.detected_industry != detected:
        biz.detected_industry = detected
        db.commit()

    sf = get_primary_sales_frame(frames)
    has_date_series = False
    distinct_dates = 0
    if sf and "date" in sf.concept_map:
        sdf = normalize_sales_df(sf)
        valid_dt = sdf["_date"].dropna()
        if len(valid_dt) > 0:
            has_date_series = True
            distinct_dates = int(valid_dt.dt.date.nunique())

    modules = compute_available_modules(
        all_concepts=all_concepts,
        sheet_categories=sheet_cats,
        total_sales_rows=len(sf.df) if sf else total_rows,
        has_date_series=has_date_series,
        distinct_dates=distinct_dates,
        industry=detected,
    )
    profile = INDUSTRY_PROFILES.get(detected, INDUSTRY_PROFILES["other"])
    return {
        "business_id": biz.id,
        "industry": detected,
        "industry_label": profile["label"],
        "resource_label": profile["resource_label"],
        "focus_metrics": profile["focus_metrics"],
        "detected_concepts": sorted(all_concepts),
        "sheet_categories": sorted(sheet_cats),
        "modules": modules,
    }
