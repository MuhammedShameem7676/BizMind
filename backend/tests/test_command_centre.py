from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd
import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))
os.environ["DATABASE_URL"] = f"sqlite:///{(BACKEND_ROOT / 'test_cc.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(BACKEND_ROOT / "test_cc_storage")

from app.database import Base, SessionLocal, engine, init_db
from app.engine.basket import compute_market_basket, get_combination_detail
from app.engine.explorer import compute_command_centre, get_dynamic_filters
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


def _seed(db, email: str, name: str, industry: str, sheets: dict, overrides: dict | None = None):
    u = db.query(User).filter_by(email=email).first()
    if not u:
        u = User(email=email, full_name="CC Audit", password_hash=hash_password("pw1234"))
        db.add(u); db.commit(); db.refresh(u)
    b = Business(owner_id=u.id, name=name, industry=industry, detected_industry=industry, currency="INR")
    db.add(b); db.commit(); db.refresh(b)
    ds = Dataset(business_id=b.id, original_filename=f"{name}.xlsx", file_type="xlsx", file_size_bytes=100, raw_file_path="mem", file_sha256="c"*64, status="validated", sheet_count=len(sheets))
    db.add(ds); db.commit(); db.refresh(ds)
    for sname, df in sheets.items():
        prof = profile_dataframe(df, sname)
        sh = DatasetSheet(dataset_id=ds.id, sheet_name=sname, category=prof["category"], row_count=prof["row_count"], column_count=prof["column_count"], duplicate_count=prof["duplicate_count"], missing_cell_count=prof["missing_cell_count"], data_quality_score=prof["data_quality_score"], mapping_confirmed=True, profile_json=prof["profile_json"])
        db.add(sh); db.commit(); db.refresh(sh)
        sh.processed_path = save_processed_copy(prof["df_clean_headers"], b.id, sh.id)
        sh_ov = (overrides or {}).get(sname, {})
        for cm in prof["columns"]:
            concept = sh_ov.get(cm["original_name"], cm["confirmed_concept"])
            db.add(ColumnMapping(sheet_id=sh.id, original_name=cm["original_name"], detected_dtype=cm["detected_dtype"], suggested_concept=cm["suggested_concept"], confirmed_concept=concept, confidence=cm["confidence"], sample_values=cm["sample_values"], missing_count=cm["missing_count"], missing_pct=cm["missing_pct"], unique_count=cm["unique_count"], is_identifier=cm["is_identifier"], stats_json=cm["stats_json"]))
        db.commit()
    return b


def test_market_basket_exact_support_confidence_lift(db):
    """
    Known 10-transaction supermarket dataset:
      T1: Bread, Jam, Bread (duplicate Bread inside same txn must NOT double count!)
      T2: Bread, Jam
      T3: Bread, Jam
      T4: Bread, Jam
      T5: Bread
      T6: Jam
      T7: Milk, Cereal
      T8: Milk, Cereal
      T9: Milk
      T10: Chips
    Ground truth for (Bread, Jam):
      N=10, count(Bread)=5, count(Jam)=5, count(Bread & Jam)=4
      Support = 4/10 = 40.0%
      Confidence(Bread -> Jam) = 4/5 = 80.0%
      Lift = 0.80 / 0.50 = 1.60
    """
    rows = [
        ("2026-10-01", "T1", "Bread", "Bakery", 2, 40, 20, 80),
        ("2026-10-01", "T1", "Jam", "Pantry", 1, 90, 50, 90),
        ("2026-10-01", "T1", "Bread", "Bakery", 1, 40, 20, 40),  # dup inside basket
        ("2026-10-02", "T2", "Bread", "Bakery", 1, 40, 20, 40),
        ("2026-10-02", "T2", "Jam", "Pantry", 1, 90, 50, 90),
        ("2026-10-03", "T3", "Bread", "Bakery", 1, 40, 20, 40),
        ("2026-10-03", "T3", "Jam", "Pantry", 1, 90, 50, 90),
        ("2026-10-04", "T4", "Bread", "Bakery", 1, 40, 20, 40),
        ("2026-10-04", "T4", "Jam", "Pantry", 1, 90, 50, 90),
        ("2026-10-05", "T5", "Bread", "Bakery", 1, 40, 20, 40),
        ("2026-10-06", "T6", "Jam", "Pantry", 1, 90, 50, 90),
        ("2026-10-07", "T7", "Milk", "Dairy", 1, 60, 40, 60),
        ("2026-10-07", "T7", "Cereal", "Pantry", 1, 180, 100, 180),
        ("2026-10-08", "T8", "Milk", "Dairy", 1, 60, 40, 60),
        ("2026-10-08", "T8", "Cereal", "Pantry", 1, 180, 100, 180),
        ("2026-10-09", "T9", "Milk", "Dairy", 1, 60, 40, 60),
        ("2026-10-10", "T10", "Chips", "Snacks", 1, 30, 15, 30),
    ]
    df = pd.DataFrame(rows, columns=["date", "receipt_no", "product", "category", "quantity", "selling_price", "unit_cp", "revenue"])
    b = _seed(db, "mb1@example.com", "Basket Mart", "retail", {"POS": df})

    mb = compute_market_basket(db, b.id, min_support=0.1, min_confidence=0.2, min_lift=1.0)
    assert mb["available"] is True
    assert mb["total_transactions"] == 10
    assert mb["multi_item_baskets"] == 6

    bj = next(r for r in mb["rules"] if {r["product_a"], r["product_b"]} == {"Bread", "Jam"})
    assert bj["together_count"] == 4
    assert bj["support_pct"] == 40.0
    assert bj["confidence_pct"] == 80.0
    assert bj["lift"] == 1.6

    det = get_combination_detail(db, b.id, "Bread", "Jam")
    assert det["found"] is True
    assert len(det["merchandising_actions"]) >= 2


def test_market_basket_honest_empty_without_multi_item(db):
    df = pd.DataFrame({
        "date": ["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05", "2026-10-06"],
        "receipt_no": ["R1", "R2", "R3", "R4", "R5", "R6"],
        "product": ["A", "B", "C", "A", "B", "C"],
        "revenue": [100, 200, 300, 100, 200, 300],
    })
    b = _seed(db, "mb2@example.com", "Single Item Shop", "retail", {"Sales": df})
    mb = compute_market_basket(db, b.id)
    assert mb["available"] is False
    assert "2 or more distinct items" in mb["reason"]


def test_dynamic_filters_and_non_supermarket_command_centre(db):
    """Non-supermarket manufacturing dataset generates Factory/Machine filters (zero hardcoded retail filters!)."""
    df = pd.DataFrame({
        "prod_dt": pd.date_range("2026-10-01", periods=10).strftime("%Y-%m-%d"),
        "part_name": ["Bolt", "Gear", "Valve", "Bolt", "Gear"] * 2,
        "machine": ["CNC-1", "CNC-2", "CNC-1", "CNC-2", "CNC-1"] * 2,
        "factory": ["Pune", "Chennai"] * 5,
        "quantity": [10, 20, 15, 12, 18] * 2,
        "revenue": [1000, 2500, 1800, 1200, 2200] * 2,
        "unit_cp": [50, 70, 60, 50, 70] * 2,
    })
    b = _seed(db, "cc1@example.com", "Bharat Precision", "manufacturing", {"Batches": df})

    fl = get_dynamic_filters(db, b.id)
    col_names = {d["column"] for d in fl["dimensions"]}
    assert "machine" in col_names
    assert "factory" in col_names

    # Unfiltered total revenue
    cc_all = compute_command_centre(db, b.id, "manufacturing")
    rev_all = next(m["value"] for m in cc_all["overview_metrics"] if m["key"] == "revenue")
    assert rev_all == 17400.0
    chart_ids = {c["id"] for c in cc_all["available_charts"]}
    assert {"revenue_trend", "pareto_products", "price_volume_scatter", "weekday_heatmap"}.issubset(chart_ids)
    # Pareto cumulative ends at 100%
    assert cc_all["pareto_products"][-1]["cumulative_pct"] == pytest.approx(100.0, abs=0.2)

    # Filtered strictly to factory='Pune' -> exact backend recalculation!
    cc_pune = compute_command_centre(db, b.id, "manufacturing", filters={"factory": ["Pune"]})
    rev_pune = next(m["value"] for m in cc_pune["overview_metrics"] if m["key"] == "revenue")
    expected_pune = float(df[df["factory"] == "Pune"]["revenue"].sum())
    assert rev_pune == expected_pune


def test_market_basket_cross_sheet_master_and_unresolved_ids(db):
    """Product IDs resolve to readable names via Product_Master; orphan IDs show 'Unknown product' with warning."""
    txns = pd.DataFrame([
        ("T1", "P001"), ("T1", "P002"),
        ("T2", "P001"), ("T2", "P002"),
        ("T3", "P001"), ("T3", "P002"),
        ("T4", "P001"), ("T4", "P999"),  # orphan ID P999 not in master
        ("T5", "P001"), ("T5", "P999"),
        ("T6", "P002"),
    ], columns=["txn_id", "product_id"])
    master = pd.DataFrame([
        ("P001", "Whole Wheat Bread", "Bakery"),
        ("P002", "Strawberry Jam", "Spreads"),
    ], columns=["product_id", "product_name", "category"])

    b = _seed(
        db,
        "mb3@example.com",
        "Master Lookup Mart",
        "retail",
        {"Transactions": txns, "Product_Master": master},
        overrides={"Transactions": {"product_id": "product"}},
    )
    mb = compute_market_basket(db, b.id, min_support=0.1, min_confidence=0.2, min_lift=0.8)
    assert mb["available"] is True
    assert mb["product_names_resolved"] is True
    assert mb["unresolved_product_count"] > 0

    pair_names = {(r["product_a"], r["product_b"]) for r in mb["rules"]}
    assert any({"Whole Wheat Bread", "Strawberry Jam"} == set(p) for p in pair_names)
    assert any("Unknown product" in p for p in pair_names)
    assert not any("P001" in p or "P002" in p or "P999" in p for p in pair_names)

    # Category & search filters
    mb_bakery = compute_market_basket(db, b.id, min_support=0.1, min_confidence=0.2, min_lift=0.8, category_filter="Spreads")
    assert all("Spreads" in (r.get("category_a"), r.get("category_b")) for r in mb_bakery["rules"])
    mb_search = compute_market_basket(db, b.id, min_support=0.1, min_confidence=0.2, min_lift=0.8, search="strawberry")
    assert len(mb_search["rules"]) >= 1
    assert all("strawberry" in (r["product_a"] + " " + r["product_b"]).lower() for r in mb_search["rules"])


def test_market_basket_same_sheet_stockcode_to_description(db):
    """Same-sheet StockCode -> Description lookup resolves raw codes dynamically (Title-Cased)."""
    rows = [
        ("INV1", "22697", "GREEN REGENCY TEACUP AND SAUCER"),
        ("INV1", "22699", "ROSES REGENCY TEACUP AND SAUCER"),
        ("INV2", "22697", "GREEN REGENCY TEACUP AND SAUCER"),
        ("INV2", "22699", "ROSES REGENCY TEACUP AND SAUCER"),
        ("INV3", "22697", "GREEN REGENCY TEACUP AND SAUCER"),
        ("INV3", "22699", "ROSES REGENCY TEACUP AND SAUCER"),
        ("INV4", "22697", "GREEN REGENCY TEACUP AND SAUCER"),
        ("INV5", "22699", "ROSES REGENCY TEACUP AND SAUCER"),
        ("INV6", "10001", "RETRO CLOCK"),
    ]
    df = pd.DataFrame(rows, columns=["invoice_no", "stock_code", "description"])
    b = _seed(
        db,
        "mb4@example.com",
        "Code Lookup Store",
        "retail",
        {"Invoices": df},
        overrides={"Invoices": {"stock_code": "product"}},
    )
    # Verify stock_code is NOT misclassified as stock_quantity
    prof = profile_dataframe(df, "Invoices")
    stock_map = next(c["confirmed_concept"] for c in prof["columns"] if c["original_name"] == "stock_code")
    assert stock_map != "stock_quantity"
    mb = compute_market_basket(db, b.id, min_support=0.1, min_confidence=0.2, min_lift=1.0)
    assert mb["available"] is True
    assert mb["product_names_resolved"] is True
    assert mb["unresolved_product_count"] == 0
    r0 = mb["rules"][0]
    assert "Green Regency Teacup And Saucer" in (r0["product_a"], r0["product_b"])
    assert "Roses Regency Teacup And Saucer" in (r0["product_a"], r0["product_b"])
    assert "22697" not in (r0["product_a"], r0["product_b"])


def test_cross_sheet_product_master_cost_and_discounts(db):
    """If Transaction_Items lacks cost, join Unit_Cost_INR from Product_Master to compute exact Gross Profit."""
    txns = pd.DataFrame([
        ("2026-10-01", "TX1", "P001", "Bread", "Bakery", 2, 40, 0, 80),
        ("2026-10-01", "TX1", "P002", "Jam", "Spreads", 1, 120, 10, 108),  # ₹12 discount
    ], columns=["Transaction_Date", "Transaction_ID", "Product_ID", "Product_Name", "Category", "Quantity", "Unit_Price_INR", "Discount_Percent", "Line_Total_INR"])
    master_with_cost = pd.DataFrame([
        ("P001", "Bread", "Bakery", 40, 25),   # cost = 2*25 = 50
        ("P002", "Jam", "Spreads", 120, 70),   # cost = 1*70 = 70
    ], columns=["Product_ID", "Product_Name", "Category", "Unit_Price_INR", "Unit_Cost_INR"])

    b = _seed(db, "cost1@example.com", "Master Cost Mart", "retail", {"Transaction_Items": txns, "Product_Master": master_with_cost})
    cc = compute_command_centre(db, b.id, "retail")
    rev = next(m["value"] for m in cc["overview_metrics"] if m["key"] == "revenue")
    gp = next(m["value"] for m in cc["overview_metrics"] if m["key"] == "gross_profit")
    disc = next((m["value"] for m in cc["overview_metrics"] if m["key"] == "discounts_given"), None)
    assert rev == 188.0
    # COGS = 50 + 70 = 120 -> Gross Profit = 188 - 120 = 68.0
    assert gp == 68.0
    assert disc == 12.0

    # Without cost in either sheet, Gross Profit MUST remain None (never fabricated!)
    master_no_cost = master_with_cost.drop(columns=["Unit_Cost_INR"])
    b2 = _seed(db, "cost2@example.com", "No Cost Mart", "retail", {"Transaction_Items": txns, "Product_Master": master_no_cost})
    cc2 = compute_command_centre(db, b2.id, "retail")
    gp2 = next(m for m in cc2["overview_metrics"] if m["key"] == "gross_profit")
    assert gp2["value"] is None
    assert gp2["available"] is False
    assert "Unit_Cost_INR" in gp2["reason"]


