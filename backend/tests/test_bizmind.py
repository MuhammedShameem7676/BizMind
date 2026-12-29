from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

# Ensure backend root is on path & use isolated test database
BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))
os.environ["DATABASE_URL"] = f"sqlite:///{(BACKEND_ROOT / 'test_bizmind.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(BACKEND_ROOT / "test_storage")
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, engine, init_db
from app.main import app


@pytest.fixture(scope="module")
def client():
    Base.metadata.drop_all(bind=engine)
    init_db()
    with TestClient(app) as c:
        yield c


def _auth_header(client: TestClient, email: str, name: str = "Test Owner", password: str = "password123"):
    r = client.post("/api/v1/auth/register", json={"email": email, "full_name": name, "password": password})
    if r.status_code == 400:
        r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code in (200, 201), r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health(client: TestClient):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_auth_and_user_isolation(client: TestClient):
    h_a = _auth_header(client, "alice@bizmind.example.com", "Alice")
    h_b = _auth_header(client, "bob@bizmind.example.com", "Bob")

    biz_a = client.post("/api/v1/businesses", json={"name": "Alice Bakery", "industry": "restaurant"}, headers=h_a)
    assert biz_a.status_code == 201
    biz_a_id = biz_a.json()["id"]

    # Bob must NOT be able to access Alice's business
    r_denied = client.get(f"/api/v1/businesses/{biz_a_id}", headers=h_b)
    assert r_denied.status_code == 404

    r_dash_denied = client.get(f"/api/v1/businesses/{biz_a_id}/analytics/dashboard", headers=h_b)
    assert r_dash_denied.status_code == 404


def test_csv_upload_unfamiliar_columns_and_duplicates(client: TestClient):
    h = _auth_header(client, "uploader@bizmind.example.com")
    biz = client.post("/api/v1/businesses", json={"name": "Unfamiliar Shop", "industry": "auto"}, headers=h).json()
    bid = biz["id"]

    # Intentionally weird column names + duplicate row + missing cell
    df = pd.DataFrame({
        "bill_dt": pd.date_range("2026-10-01", periods=15).strftime("%Y-%m-%d").tolist() + ["2026-10-01"],
        "receipt_no": [f"R-{i}" for i in range(15)] + ["R-0"],
        "buyer_id": [f"C-{i % 5}" for i in range(15)] + ["C-0"],
        "dish_name": ["Item A", "Item B", "Item C"] * 5 + ["Item A"],
        "menu_section": ["Cat1", "Cat2", None] * 5 + ["Cat1"],
        "plates": [2, 3, 1, 4, 2] * 3 + [2],
        "unit_cp": [5.0] * 16,
        "bill_total": [25.0, 40.0, 12.0, 50.0, 28.0] * 3 + [25.0],
    })
    csv_bytes = df.to_csv(index=False).encode("utf-8")

    r = client.post(
        f"/api/v1/businesses/{bid}/datasets/upload",
        files={"file": ("weird_pos.csv", csv_bytes, "text/csv")},
        headers=h,
    )
    assert r.status_code == 201, r.text
    ds = r.json()
    sh = ds["sheets"][0]
    assert sh["duplicate_count"] >= 1
    assert sh["missing_cell_count"] >= 5

    # Verify smart semantic suggestions
    sug_map = {c["original_name"]: c["suggested_concept"] for c in sh["columns"]}
    assert sug_map["bill_dt"] == "date"
    assert sug_map["bill_total"] == "revenue"
    assert sug_map["buyer_id"] == "customer_id"

    # Confirm mapping (saves to MappingMemory)
    payload = {
        "category": "sales",
        "mappings": [
            {"column_id": c["id"], "confirmed_concept": c["suggested_concept"]}
            for c in sh["columns"]
        ],
    }
    cr = client.post(
        f"/api/v1/businesses/{bid}/datasets/{ds['id']}/sheets/{sh['id']}/confirm-mapping",
        json=payload,
        headers=h,
    )
    assert cr.status_code == 200
    assert cr.json()["mapping_confirmed"] is True
    assert "checks" in cr.json()["validation"]


    # Verify cleaning dry-run preview leaves file untouched, apply mutates processed copy ONLY,
    # raw file SHA-256 stays unchanged, and restore brings back exact original row count!
    orig_rows = sh["row_count"]
    orig_sha = ds["file_sha256"]
    dry = client.post(
        f"/api/v1/businesses/{bid}/datasets/{ds['id']}/sheets/{sh['id']}/clean",
        json={"remove_duplicates": True, "trim_whitespace": True, "dry_run": True},
        headers=h,
    )
    assert dry.status_code == 200, dry.text
    assert dry.json()["dry_run"] is True
    assert dry.json()["summary"]["duplicates_removed"] >= 1

    # Confirm row count NOT modified during dry run
    ds_check = client.get(f"/api/v1/businesses/{bid}/datasets", headers=h).json()[0]
    assert ds_check["sheets"][0]["row_count"] == orig_rows

    # Apply cleaning to processed copy
    applied = client.post(
        f"/api/v1/businesses/{bid}/datasets/{ds['id']}/sheets/{sh['id']}/clean",
        json={"remove_duplicates": True, "trim_whitespace": True, "dry_run": False},
        headers=h,
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["applied"] is True
    assert applied.json()["summary"]["rows_after"] == orig_rows - applied.json()["summary"]["duplicates_removed"]

    ds_after = client.get(f"/api/v1/businesses/{bid}/datasets", headers=h).json()[0]
    assert ds_after["file_sha256"] == orig_sha  # Raw file immutable!
    assert ds_after["sheets"][0]["duplicate_count"] == 0

    # One-click restore back to original raw file
    restored = client.post(
        f"/api/v1/businesses/{bid}/datasets/{ds['id']}/sheets/{sh['id']}/restore",
        headers=h,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["restored"] is True
    assert restored.json()["row_count"] == orig_rows


def test_demo_businesses_full_pipeline(client: TestClient):
    r_demo = client.post("/api/v1/auth/demo")
    assert r_demo.status_code == 200, r_demo.text
    headers = {"Authorization": f"Bearer {r_demo.json()['access_token']}"}

    biz_list = client.get("/api/v1/businesses", headers=headers).json()
    assert len(biz_list) == 4
    names = {b["name"] for b in biz_list}
    assert "FreshMart Supermarket" in names
    assert "SpiceRoute Bistro" in names
    assert "LoomCraft Textiles" in names
    assert "PrecisionParts Mfg" in names

    # Test full suite on Supermarket demo
    mart = next(b for b in biz_list if b["name"] == "FreshMart Supermarket")
    mid = mart["id"]

    # Modules
    mods = client.get(f"/api/v1/businesses/{mid}/modules", headers=headers).json()
    assert mods["industry"] == "retail"
    assert any(m["key"] == "forecasting" and m["available"] for m in mods["modules"])

    # Dashboard
    dash = client.get(f"/api/v1/businesses/{mid}/analytics/dashboard?granularity=monthly", headers=headers).json()
    assert dash["has_data"] is True
    assert dash["kpis"]["revenue"]["value"] > 0
    assert dash["kpis"]["gross_profit"]["available"] is True
    assert dash["kpis"]["net_profit"]["available"] is True

    # Drill-down
    dd = client.get(f"/api/v1/businesses/{mid}/analytics/drilldown?limit=10", headers=headers).json()
    assert dd["total_matched"] > 0
    assert len(dd["rows"]) == 10

    # Relationships across sheets
    rels = client.get(f"/api/v1/businesses/{mid}/datasets/relationships", headers=headers).json()
    assert len(rels["relationships"]) >= 1

    # Forecasting
    fc = client.get(f"/api/v1/businesses/{mid}/ml/forecast?horizon_days=30", headers=headers).json()
    assert fc["available"] is True
    assert len(fc["forecast"]) == 30
    assert fc["selected_model"]["rmse"] >= 0
    assert fc["selected_model"]["wape_pct"] is not None

    # Anomalies
    anom = client.get(f"/api/v1/businesses/{mid}/ml/anomalies", headers=headers).json()
    assert anom["available"] is True
    assert anom["total_anomalies"] >= 1
    assert "not evidence of fraud" in anom["note"]

    # Customers
    cust = client.get(f"/api/v1/businesses/{mid}/ml/customers", headers=headers).json()
    assert cust["available"] is True
    assert cust["summary"]["total_customers"] >= 20
    assert len(cust["segments"]) >= 2

    # Inventory
    inv = client.get(f"/api/v1/businesses/{mid}/ml/inventory", headers=headers).json()
    assert inv["available"] is True
    assert inv["summary"]["stockout_risks"] >= 1

    # Finance + What-If Simulator
    fin = client.get(f"/api/v1/businesses/{mid}/finance", headers=headers).json()
    assert fin["available"] is True
    assert fin["break_even"]["available"] is True

    sim = client.post(
        f"/api/v1/businesses/{mid}/finance/simulate",
        json={"name": "Cut Expenses 10%", "expense_change_pct": -10.0, "save": True},
        headers=headers,
    ).json()
    assert sim["available"] is True
    assert sim["projected"]["net_profit"] > sim["baseline"]["net_profit"]
    assert "saved_id" in sim

    # Insights
    ins = client.get(f"/api/v1/businesses/{mid}/insights", headers=headers).json()
    assert ins["has_data"] is True
    assert len(ins["insights"]) >= 3

    # AI Assistant accurate unconfigured status (no key configured, never fakes AI)
    chat = client.post(
        f"/api/v1/businesses/{mid}/assistant/chat",
        json={"message": "What is my revenue and net profit?"},
        headers=h_headers if False else headers,
    ).json()
    assert chat["message"]["metadata"]["mode"] == "unconfigured"
    assert chat["message"]["metadata"]["ai_status"] == "unconfigured"
    assert "AI Provider Not Configured" in chat["message"]["content"]

    # AI Insights accurate unconfigured status
    ins_resp = client.get(f"/api/v1/businesses/{mid}/insights", headers=headers).json()
    assert ins_resp["ai_status"] == "unconfigured"

    # AI settings never leak keys
    ai_cfg = client.get("/api/v1/settings/ai/providers", headers=headers).json()
    assert ai_cfg["active_provider"] is None
    assert len(ai_cfg["providers"]) == 3

    # Reports download (PDF & Excel)
    pdf = client.get(f"/api/v1/businesses/{mid}/reports/pdf", headers=headers)
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")

    xlsx = client.get(f"/api/v1/businesses/{mid}/reports/excel", headers=headers)
    assert xlsx.status_code == 200
    assert len(xlsx.content) > 2000

    # Verify Textile & Manufacturing industry adaptation
    textile = next(b for b in biz_list if b["name"] == "LoomCraft Textiles")
    t_mods = client.get(f"/api/v1/businesses/{textile['id']}/modules", headers=headers).json()
    assert t_mods["industry"] == "textile"
    assert any(m["key"] == "variants" and m["available"] for m in t_mods["modules"])

    mfg = next(b for b in biz_list if b["name"] == "PrecisionParts Mfg")
    m_inv = client.get(f"/api/v1/businesses/{mfg['id']}/ml/inventory", headers=headers).json()
    assert m_inv["operations_summary"]["total_production_output"] > 0
