from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))
os.environ["DATABASE_URL"] = f"sqlite:///{(BACKEND_ROOT / 'test_ds_audit.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(BACKEND_ROOT / "test_ds_storage")

from app.database import Base, SessionLocal, engine, init_db
from app.demo.generator import (
    _build_manufacturing_sheets,
    _build_supermarket_sheets,
    _build_textile_sheets,
    seed_demo_businesses_for_user,
)
from app.engine.analytics import compute_dashboard_summary
from app.engine.financial import compute_financial_intelligence, simulate_scenario
from app.engine.forecasting import generate_business_forecast
from app.engine.ingestion import profile_dataframe, save_processed_copy
from app.engine.inventory import compute_inventory_optimization
from app.models import Business, ColumnMapping, Dataset, DatasetSheet, User
from app.security import hash_password


@pytest.fixture(scope="module")
def db():
    Base.metadata.drop_all(bind=engine)
    init_db()
    session = SessionLocal()
    yield session
    session.close()


def _create_biz_with_sheets(db, email: str, name: str, industry: str, sheets: dict):
    u = db.query(User).filter_by(email=email).first()
    if not u:
        u = User(email=email, full_name="DS Audit", password_hash=hash_password("audit123"))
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
        file_sha256="0" * 64,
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


def test_freshmart_exact_ground_truth_reproducibility(db):
    """Verify every FreshMart KPI matches independent pandas calculations to the penny."""
    _, sheets = _build_supermarket_sheets()
    s = sheets["POS_Sales"]
    exp = sheets["Operating_Expenses"]

    true_rev = round(float(s["line_total"].sum()), 2)
    true_cogs = round(float((s["units_sold"] * s["unit_cp"]).sum()), 2)
    true_gp = round(true_rev - true_cogs, 2)
    true_opex = round(float(exp["exp_amount"].sum()), 2)
    true_net = round(true_gp - true_opex, 2)
    true_units = int(s["units_sold"].sum())
    true_txns = int(s["receipt_no"].nunique())

    biz = _create_biz_with_sheets(db, "gt1@example.com", "FreshMart GT", "retail", sheets)
    dash = compute_dashboard_summary(db, biz.id, granularity="monthly")
    fin = compute_financial_intelligence(db, biz.id)

    assert dash["kpis"]["revenue"]["value"] == pytest.approx(true_rev, abs=0.02)
    assert dash["kpis"]["products_sold"]["value"] == pytest.approx(true_units, abs=0.01)
    assert dash["kpis"]["transactions"]["value"] == true_txns
    assert dash["kpis"]["aov"]["value"] == pytest.approx(true_rev / true_txns, abs=0.02)
    assert dash["kpis"]["gross_profit"]["value"] == pytest.approx(true_gp, abs=0.05)
    assert dash["kpis"]["expenses"]["value"] == pytest.approx(true_opex, abs=0.02)
    assert dash["kpis"]["net_profit"]["value"] == pytest.approx(true_net, abs=0.05)

    # Verify COGS and break-even math independently
    assert fin["pnl_statement"]["cogs"] == pytest.approx(true_cogs, abs=0.05)
    cm_ratio = (true_rev - true_cogs) / true_rev
    expected_be = round(true_opex / cm_ratio, 2)
    assert fin["break_even"]["break_even_revenue"] == pytest.approx(expected_be, abs=1.0)
    assert fin["break_even"]["fixed_only_break_even_revenue"] is not None

    # Verify sales vs expense date-range mismatch warning is surfaced
    assert any("mismatch" in w.lower() for w in dash["data_quality_warnings"])

    # Verify sales-driven inventory demand & unbiased full-calendar ROP math
    inv = compute_inventory_optimization(db, biz.id, industry="retail")
    assert all(it["demand_source"] == "sales_history" for it in inv["items"])
    # Check one item's ROP formula by hand
    milk = next(it for it in inv["items"] if it["item"] == "Whole Milk 1L")
    min_dt = pd.to_datetime(s["txn_dt"]).min()
    max_dt = pd.to_datetime(s["txn_dt"]).max()
    cal = pd.date_range(min_dt, max_dt, freq="D")
    m_daily = (
        s[s["sku_name"] == "Whole Milk 1L"]
        .groupby(pd.to_datetime(s["txn_dt"]))["units_sold"]
        .sum()
        .reindex(cal, fill_value=0.0)
    )
    expected_avg = float(m_daily.mean())
    expected_std = float(m_daily.std(ddof=1))
    expected_ss = round(1.65 * expected_std * np.sqrt(milk["lead_time_days"]), 1)
    assert milk["avg_daily_demand"] == pytest.approx(expected_avg, abs=0.02)
    assert milk["safety_stock"] == pytest.approx(expected_ss, abs=0.2)


def test_known_hand_calculated_dataset_with_nulls_and_dups(db):
    """Test missing values (NOT zero-filled), duplicate detection, and exact What-If math."""
    sales = pd.DataFrame({
        "date": ["2026-10-01", "2026-10-02", "2026-10-02", "2026-10-03"],
        "product": ["Alpha", "Beta", "Beta", "Gamma"],
        "quantity": [10, 5, 5, 2],
        "unit_cost": [4.0, 6.0, 6.0, 10.0],
        "revenue": [100.0, 50.0, 50.0, None],  # Gamma has NaN revenue (must be excluded, not zeroed!)
    })
    exp = pd.DataFrame({
        "date": ["2026-10-01", "2026-10-02"],
        "expense_category": ["Store Rent", "Staff Salaries"],
        "expense_amount": [40.0, 20.0],
    })
    biz = _create_biz_with_sheets(db, "gt2@example.com", "Known Co", "retail", {"Sales": sales, "Expenses": exp})
    dash = compute_dashboard_summary(db, biz.id, granularity="daily")

    # Revenue = 100 + 50 + 50 = 200 (records preserved incl duplicate, NaN flagged!)
    assert dash["kpis"]["revenue"]["value"] == 200.0
    assert any("duplicate" in w.lower() for w in dash["data_quality_warnings"])
    assert any("missing/non-numeric revenue" in w.lower() for w in dash["data_quality_warnings"])

    # What-If: +10% price, +20% volume, -25% non-emp OpEx (Rent: 40 -> 30, Salaries stay 20)
    # Proj Rev = 200 * 1.1 * 1.2 = 264.0
    sim = simulate_scenario(db, biz.id, price_change_pct=10.0, volume_change_pct=20.0, expense_change_pct=-25.0)
    assert sim["projected"]["revenue"] == 264.0
    assert sim["projected"]["expenses"] == 50.0  # 30 non-emp + 20 salary


def test_textile_and_manufacturing_mappings_and_forecast_calibration(db):
    """Verify garment_style & dispatch_value map cleanly and forecasts disclose calendar gaps."""
    _, tex = _build_textile_sheets()
    tbiz = _create_biz_with_sheets(db, "gt3@example.com", "LoomCraft GT", "textile", tex)
    tdash = compute_dashboard_summary(db, tbiz.id, granularity="monthly")
    assert len(tdash["top_products"]) >= 5
    assert tdash["kpis"]["gross_profit"]["available"] is True

    _, mfg = _build_manufacturing_sheets()
    mbiz = _create_biz_with_sheets(db, "gt4@example.com", "PrecisionParts GT", "manufacturing", mfg)
    mdash = compute_dashboard_summary(db, mbiz.id, granularity="monthly")
    assert mdash["kpis"]["revenue"]["value"] == pytest.approx(float(mfg["Production_Batches"]["dispatch_value"].sum()), abs=0.05)

    # Manufacturing skips Sundays -> forecast must explicitly disclose imputed_zero_days!
    fc = generate_business_forecast(db, mbiz.id, target_metric="revenue", horizon_days=14)
    assert fc["available"] is True
    assert fc["imputed_zero_days"] >= 8
    assert fc["methodology"]["interval_sigma"] >= fc["selected_model"]["rmse"]
    assert any("missing calendar day" in lim.lower() for lim in fc["limitations"])
