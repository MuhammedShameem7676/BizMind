from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd
import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))
os.environ["DATABASE_URL"] = f"sqlite:///{(BACKEND_ROOT / 'test_impact.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(BACKEND_ROOT / "test_impact_storage")

from app.database import Base, SessionLocal, engine, init_db
from app.demo.generator import _build_restaurant_sheets, _build_supermarket_sheets
from app.engine.impact import compute_business_impact_and_roadmap
from app.engine.ingestion import profile_dataframe, save_processed_copy
from app.models import Business, ColumnMapping, Dataset, DatasetSheet, User
from app.security import hash_password


@pytest.fixture(scope="module")
def db():
    Base.metadata.drop_all(bind=engine)
    init_db()
    session = SessionLocal()
    yield session
    session.close()


def _seed_business(db, email: str, name: str, industry: str, sheets: dict):
    u = db.query(User).filter_by(email=email).first()
    if not u:
        u = User(email=email, full_name="Impact Test", password_hash=hash_password("pw1234"))
        db.add(u)
        db.commit()
        db.refresh(u)
    b = Business(owner_id=u.id, name=name, industry=industry, detected_industry=industry, currency="INR")
    db.add(b)
    db.commit()
    db.refresh(b)
    ds = Dataset(
        business_id=b.id,
        original_filename=f"{name}.xlsx",
        file_type="xlsx",
        file_size_bytes=100,
        raw_file_path="memory",
        file_sha256="1" * 64,
        status="validated",
        sheet_count=len(sheets),
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    for sname, df in sheets.items():
        prof = profile_dataframe(df, sname)
        sh = DatasetSheet(
            dataset_id=ds.id,
            sheet_name=sname,
            category=prof["category"],
            row_count=prof["row_count"],
            column_count=prof["column_count"],
            duplicate_count=prof["duplicate_count"],
            missing_cell_count=prof["missing_cell_count"],
            data_quality_score=prof["data_quality_score"],
            mapping_confirmed=True,
            profile_json=prof["profile_json"],
        )
        db.add(sh)
        db.commit()
        db.refresh(sh)
        sh.processed_path = save_processed_copy(prof["df_clean_headers"], b.id, sh.id)
        for cm in prof["columns"]:
            db.add(ColumnMapping(
                sheet_id=sh.id,
                original_name=cm["original_name"],
                detected_dtype=cm["detected_dtype"],
                suggested_concept=cm["suggested_concept"],
                confirmed_concept=cm["confirmed_concept"],
                confidence=cm["confidence"],
                sample_values=cm["sample_values"],
                missing_count=cm["missing_count"],
                missing_pct=cm["missing_pct"],
                unique_count=cm["unique_count"],
                is_identifier=cm["is_identifier"],
                stats_json=cm["stats_json"],
            ))
        db.commit()
    return b


def test_full_impact_health_score_and_roi_levers(db):
    _, sheets = _build_supermarket_sheets()
    b = _seed_business(db, "imp1@example.com", "FreshMart Impact", "retail", sheets)
    res = compute_business_impact_and_roadmap(db, b.id, b.name, "retail", "INR")

    assert res["has_data"] is True
    assert 0 <= res["health_score"] <= 100
    assert len(res["pillars"]) == 5
    # Weights must normalize cleanly to ~100%
    assert abs(sum(p["normalized_weight_pct"] for p in res["pillars"]) - 100.0) <= 0.5
    assert res["total_estimated_upside"] > 0
    assert len(res["opportunities"]) >= 3
    assert len(res["roadmap"]) >= 3
    assert "₹" in res["executive_brief_markdown"]
    # Verify exact sum equals total_estimated_upside
    assert res["total_estimated_upside"] == pytest.approx(
        sum(o["estimated_impact"] for o in res["opportunities"]), abs=0.05
    )


def test_minimal_dataset_excludes_missing_pillars(db):
    """Never fabricate inventory, customer, or profitability pillars when data is missing."""
    df = pd.DataFrame({
        "date": ["2026-10-01", "2026-10-02", "2026-10-03"],
        "revenue": [1000.0, 1200.0, 1500.0],
    })
    b = _seed_business(db, "imp2@example.com", "Minimal Shop", "other", {"Sales": df})
    res = compute_business_impact_and_roadmap(db, b.id, b.name, "other", "INR")

    assert res["has_data"] is True
    keys = {p["key"] for p in res["pillars"]}
    assert "data_readiness" in keys
    assert "inventory" not in keys
    assert "retention" not in keys
    assert abs(sum(p["normalized_weight_pct"] for p in res["pillars"]) - 100.0) <= 0.5


def test_restaurant_wastage_lever_computed(db):
    _, sheets = _build_restaurant_sheets()
    b = _seed_business(db, "imp3@example.com", "SpiceRoute Impact", "restaurant", sheets)
    res = compute_business_impact_and_roadmap(db, b.id, b.name, "restaurant", "INR")
    assert any(o["id"] == "opp-waste-cut" for o in res["opportunities"])
