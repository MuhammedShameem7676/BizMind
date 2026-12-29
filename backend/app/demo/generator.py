from __future__ import annotations

import io
from datetime import datetime, timedelta
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.engine.ingestion import profile_dataframe, save_processed_copy, save_raw_immutable
from app.engine.validation import validate_sheet
from app.models import Business, ColumnMapping, Dataset, DatasetSheet


def _make_excel_bytes(sheets: Dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)
    return buf.getvalue()


def _build_supermarket_sheets() -> Tuple[str, Dict[str, pd.DataFrame]]:
    rng = np.random.default_rng(101)
    end_dt = datetime(2026, 12, 20)
    start_dt = end_dt - timedelta(days=119)

    catalog = [
        ("Whole Milk 1L", "Dairy", 2.40, 1.55),
        ("Greek Yogurt 500g", "Dairy", 4.50, 2.70),
        ("Artisan Sourdough", "Bakery", 5.20, 2.40),
        ("Free-Range Eggs 12pk", "Dairy", 5.80, 3.60),
        ("Extra Virgin Olive Oil", "Pantry", 13.50, 8.90),
        ("Basmati Rice 5kg", "Pantry", 11.20, 7.80),
        ("Cold Brew Coffee", "Beverages", 4.80, 2.10),
        ("Fresh Strawberries", "Produce", 4.90, 3.00),
        ("Organic Spinach", "Produce", 3.40, 1.85),
        ("Dark Chocolate 70%", "Snacks", 3.90, 1.95),
        ("Almond Granola", "Snacks", 6.20, 3.40),
        ("Sparkling Water 6pk", "Beverages", 5.50, 2.80),
    ]
    cust_ids = [f"CUST-{i:03d}" for i in range(1, 75)]

    rows = []
    txn_num = 10001
    for d in range(120):
        cur = start_dt + timedelta(days=d)
        # Weekend surge + upward trend + realistic anomaly
        weekend_mult = 1.35 if cur.weekday() >= 5 else 1.0
        trend_mult = 1.0 + (d / 120.0) * 0.22
        n_txns = int(rng.poisson(10 * weekend_mult * trend_mult))
        if d == 74:
            n_txns = 26  # promotional spike anomaly
        if d == 98:
            n_txns = 2   # unexpected drop anomaly
        for _ in range(max(1, n_txns)):
            item, cat, price, cost = catalog[int(rng.integers(0, len(catalog)))]
            qty = int(rng.integers(1, 6))
            # Make some customers inactive to demonstrate churn detection
            cid_pool = cust_ids[:48] if d > 75 else cust_ids
            cid = cid_pool[int(rng.integers(0, len(cid_pool)))]
            rev = round(price * qty, 2)
            rows.append({
                "txn_dt": cur.strftime("%Y-%m-%d"),
                "receipt_no": f"POS-{txn_num}",
                "buyer_id": cid,
                "sku_name": item,
                "dept_group": cat,
                "units_sold": qty,
                "unit_sp": price,
                "unit_cp": cost,
                "line_total": rev,
            })
            txn_num += 1
    sales_df = pd.DataFrame(rows)

    inv_rows = []
    for item, cat, price, cost in catalog:
        stock = int(rng.integers(18, 220))
        if item in ("Whole Milk 1L", "Cold Brew Coffee", "Fresh Strawberries"):
            stock = int(rng.integers(8, 26))  # force realistic stockout risk
        if item in ("Basmati Rice 5kg",):
            stock = 520  # overstock risk
        inv_rows.append({
            "sku_name": item,
            "dept_group": cat,
            "on_hand_qty": stock,
            "min_stock_lvl": 45 if cat in ("Dairy", "Produce") else 30,
            "vendor_name": f"{cat} Direct Co.",
            "lead_time_days": 3 if cat in ("Dairy", "Produce") else 7,
            "unit_cp": cost,
        })
    inv_df = pd.DataFrame(inv_rows)

    exp_rows = []
    for m_off in range(4):
        m_dt = (start_dt + timedelta(days=m_off * 30 + 5)).strftime("%Y-%m-%d")
        exp_rows.extend([
            {"entry_date": m_dt, "expense_type": "Store Rent", "exp_amount": 4200.00},
            {"entry_date": m_dt, "expense_type": "Staff Salaries", "exp_amount": 9800.00},
            {"entry_date": m_dt, "expense_type": "Electricity & Cold Storage", "exp_amount": round(float(1450 + rng.normal(0, 120)), 2)},
            {"entry_date": m_dt, "expense_type": "Delivery & Transport", "exp_amount": round(float(820 + rng.normal(0, 90)), 2)},
            {"entry_date": m_dt, "expense_type": "Packaging & Bags", "exp_amount": round(float(390 + rng.normal(0, 40)), 2)},
        ])
    # Expense spike anomaly
    exp_rows.append({"entry_date": (start_dt + timedelta(days=82)).strftime("%Y-%m-%d"), "expense_type": "Electricity & Cold Storage", "exp_amount": 3280.00})
    exp_df = pd.DataFrame(exp_rows)

    return "FreshMart_Supermarket_Demo.xlsx", {
        "POS_Sales": sales_df,
        "Warehouse_Stock": inv_df,
        "Operating_Expenses": exp_df,
    }


def _build_restaurant_sheets() -> Tuple[str, Dict[str, pd.DataFrame]]:
    rng = np.random.default_rng(202)
    end_dt = datetime(2026, 12, 20)
    start_dt = end_dt - timedelta(days=99)

    menu = [
        ("Butter Chicken Bowl", "Mains", 15.50, 5.20),
        ("Paneer Tikka Platter", "Starters", 12.00, 3.80),
        ("Hyderabadi Biryani", "Mains", 16.80, 5.90),
        ("Garlic Naan Basket", "Sides", 5.50, 1.30),
        ("Mango Lassi", "Beverages", 4.90, 1.40),
        ("Masala Chai", "Beverages", 3.50, 0.80),
        ("Crispy Samosa Duo", "Starters", 6.50, 1.90),
        ("Gulab Jamun", "Desserts", 6.00, 1.70),
    ]
    guests = [f"G-{i:03d}" for i in range(1, 55)]
    order_rows = []
    kot = 5001
    for d in range(100):
        cur = start_dt + timedelta(days=d)
        mult = 1.45 if cur.weekday() in (4, 5, 6) else 1.0
        n = int(rng.poisson(12 * mult))
        for _ in range(max(1, n)):
            dish, cat, price, fcost = menu[int(rng.integers(0, len(menu)))]
            plates = int(rng.integers(1, 4))
            order_rows.append({
                "order_dt": cur.strftime("%Y-%m-%d"),
                "kot_id": f"KOT-{kot}",
                "guest_ref": guests[int(rng.integers(0, len(guests)))],
                "dish_name": dish,
                "menu_section": cat,
                "plates": plates,
                "food_cost": round(fcost * plates, 2),
                "bill_total": round(price * plates, 2),
            })
            kot += 1
    orders_df = pd.DataFrame(order_rows)

    waste_rows = []
    ingredients = [("Chicken Breast", 45, 20), ("Fresh Cream", 12, 15), ("Basmati Rice", 80, 30), ("Paneer Block", 18, 12), ("Fresh Coriander", 6, 10), ("Cooking Oil", 35, 18)]
    for ing, stock, rol in ingredients:
        waste_rows.append({
            "ingredient": ing,
            "closing_stock": stock,
            "par_level": rol,
            "waste_kg": round(float(rng.uniform(2.5, 14.0)), 1),
            "vendor_nm": "FreshKitchen Supply",
            "lead_time_days": 2,
        })
    waste_df = pd.DataFrame(waste_rows)

    exp_df = pd.DataFrame([
        {"date": (start_dt + timedelta(days=m * 30 + 3)).strftime("%Y-%m-%d"), "cost_head": h, "payout_amount": round(amt + float(rng.normal(0, amt * 0.04)), 2)}
        for m in range(3)
        for h, amt in [("Kitchen Rent", 5400), ("Chef & Waitstaff Salaries", 14200), ("Gas & Utilities", 1850), ("Delivery App Commission", 2650), ("Cleaning & Linen", 620)]
    ])

    return "SpiceRoute_Bistro_Demo.xlsx", {
        "Kitchen_Orders": orders_df,
        "Ingredients_Waste": waste_df,
        "Kitchen_Expenses": exp_df,
    }


def _build_textile_sheets() -> Tuple[str, Dict[str, pd.DataFrame]]:
    rng = np.random.default_rng(303)
    end_dt = datetime(2026, 12, 20)
    start_dt = end_dt - timedelta(days=109)

    items = [
        ("Linen Kurta", "Ethnic Wear", 38.00, 17.50),
        ("Raw Silk Saree", "Festive", 95.00, 46.00),
        ("Cotton Oxford Shirt", "Casuals", 32.00, 14.00),
        ("Denim Tapered Jeans", "Bottomwear", 48.00, 22.50),
        ("Handloom Dupatta", "Accessories", 22.00, 9.50),
        ("Merino Knit Sweater", "Winterwear", 64.00, 31.00),
    ]
    sizes = ["S", "M", "L", "XL"]
    colors = ["Forest Green", "Ivory", "Indigo", "Maroon", "Charcoal"]
    clients = [f"CL-{i:03d}" for i in range(1, 60)]

    rows = []
    inv_no = 8001
    for d in range(110):
        cur = start_dt + timedelta(days=d)
        # Festive seasonal ramp towards end of period
        seasonal = 1.0 + 0.55 * np.exp(-((d - 85) ** 2) / 500.0)
        n = int(rng.poisson(9 * seasonal))
        for _ in range(max(1, n)):
            prod, cat, sp, cp = items[int(rng.integers(0, len(items)))]
            sz = sizes[int(rng.choice([0, 1, 2, 3], p=[0.18, 0.34, 0.30, 0.18]))]
            clr = colors[int(rng.integers(0, len(colors)))]
            pcs = int(rng.integers(1, 4))
            rows.append({
                "inv_dt": cur.strftime("%Y-%m-%d"),
                "invoice_no": f"TX-{inv_no}",
                "client_ref": clients[int(rng.integers(0, len(clients)))],
                "garment_style": prod,
                "collection": cat,
                "sz": sz,
                "shade": clr,
                "pcs": pcs,
                "making_cost": round(cp * pcs, 2),
                "net_sales": round(sp * pcs, 2),
            })
            inv_no += 1
    sales_df = pd.DataFrame(rows)

    stock_df = pd.DataFrame([
        {
            "garment_style": prod,
            "collection": cat,
            "closing_bal": int(rng.integers(12, 110)),
            "reorder_lvl": 35,
            "mill_supplier": f"{cat} Looms Ltd.",
            "lead_time_days": 14,
        }
        for prod, cat, _, _ in items
    ])

    exp_df = pd.DataFrame([
        {"date": (start_dt + timedelta(days=m * 30 + 1)).strftime("%Y-%m-%d"), "ledger_type": h, "expense_amt": amt}
        for m in range(4)
        for h, amt in [("Showroom Lease", 3600), ("Tailoring & Staff Payroll", 7900), ("Freight & Logistics", 1250), ("Social Media Ads", 1100)]
    ])

    return "LoomCraft_Textiles_Demo.xlsx", {
        "Showroom_Invoices": sales_df,
        "Fabric_Stock": stock_df,
        "Store_Ledger": exp_df,
    }


def _build_manufacturing_sheets() -> Tuple[str, Dict[str, pd.DataFrame]]:
    rng = np.random.default_rng(404)
    end_dt = datetime(2026, 12, 20)
    start_dt = end_dt - timedelta(days=89)

    parts = [
        ("Steel Flange B40", "Structural", 28.00, 14.50),
        ("Hydraulic Valve H12", "Hydraulics", 74.00, 41.00),
        ("CNC Bearing Housing", "Precision", 52.00, 26.50),
        ("Aluminum Bracket A8", "Structural", 19.50, 9.80),
        ("Brass Coupling C3", "Fittings", 14.00, 6.90),
    ]
    batch_rows = []
    bnum = 2001
    for d in range(90):
        cur = start_dt + timedelta(days=d)
        if cur.weekday() == 6:
            continue
        for _ in range(int(rng.integers(2, 5))):
            part, cat, sp, cp = parts[int(rng.integers(0, len(parts)))]
            out_qty = int(rng.integers(45, 160))
            scrap = int(rng.integers(1, 14))
            hrs = round(float(rng.uniform(4.5, 9.0)), 1)
            batch_rows.append({
                "prod_dt": cur.strftime("%Y-%m-%d"),
                "order_no": f"BATCH-{bnum}",
                "part_name": part,
                "dept_line": cat,
                "output_qty": out_qty,
                "scrap_qty": scrap,
                "shift_hrs": hrs,
                "mat_cost": round(cp * out_qty, 2),
                "dispatch_value": round(sp * out_qty, 2),
            })
            bnum += 1
    batches_df = pd.DataFrame(batch_rows)

    raw_df = pd.DataFrame([
        {"material_name": "Cold-Rolled Steel Rod", "on_hand_qty": 420, "min_level": 500, "supplier_name": "Apex Alloys", "lead_time_days": 10},
        {"material_name": "Aluminum Billet 6061", "on_hand_qty": 760, "min_level": 350, "supplier_name": "Metro Metals", "lead_time_days": 8},
        {"material_name": "Brass Stock 20mm", "on_hand_qty": 180, "min_level": 250, "supplier_name": "Prime Brass", "lead_time_days": 12},
        {"material_name": "Cutting Coolant L", "on_hand_qty": 140, "min_level": 60, "supplier_name": "LubriTech", "lead_time_days": 5},
    ])

    exp_df = pd.DataFrame([
        {"date": (start_dt + timedelta(days=m * 30 + 2)).strftime("%Y-%m-%d"), "expense_category": h, "expense_amount": amt}
        for m in range(3)
        for h, amt in [("Factory Rent", 8200), ("Operator Wages", 22500), ("Power & Gas", 5400), ("Machine Maintenance", 3100), ("Outbound Logistics", 2950)]
    ])

    return "PrecisionParts_Mfg_Demo.xlsx", {
        "Production_Batches": batches_df,
        "Raw_Materials": raw_df,
        "Plant_Expenses": exp_df,
    }


def seed_demo_businesses_for_user(db: Session, owner_id: str) -> List[Business]:
    """Create the 4 synthetic multi-industry demo businesses for a user."""
    specs = [
        ("FreshMart Supermarket", "retail", "Synthetic retail demo with POS sales, warehouse inventory & operating expenses.", _build_supermarket_sheets),
        ("SpiceRoute Bistro", "restaurant", "Synthetic restaurant demo with kitchen orders, food cost, ingredients & wastage.", _build_restaurant_sheets),
        ("LoomCraft Textiles", "textile", "Synthetic apparel demo with size/color variants, seasonal invoices & mill stock.", _build_textile_sheets),
        ("PrecisionParts Mfg", "manufacturing", "Synthetic manufacturing demo with production batches, scrap/wastage & shift hours.", _build_manufacturing_sheets),
    ]
    created: List[Business] = []
    for name, industry, desc, builder in specs:
        existing = (
            db.query(Business)
            .filter(Business.owner_id == owner_id, Business.name == name)
            .first()
        )
        if existing:
            created.append(existing)
            continue

        biz = Business(
            owner_id=owner_id,
            name=name,
            industry=industry,
            detected_industry=industry,
            currency="INR",
            description=desc,
            is_synthetic_demo=True,
        )
        db.add(biz)
        db.commit()
        db.refresh(biz)

        filename, sheets = builder()
        raw_bytes = _make_excel_bytes(sheets)
        raw_path, sha = save_raw_immutable(raw_bytes, filename, biz.id)

        ds = Dataset(
            business_id=biz.id,
            original_filename=filename,
            file_type="xlsx",
            file_size_bytes=len(raw_bytes),
            raw_file_path=raw_path,
            file_sha256=sha,
            status="validated",
            is_synthetic=True,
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
                category_confidence=prof["category_confidence"],
                row_count=prof["row_count"],
                column_count=prof["column_count"],
                duplicate_count=prof["duplicate_count"],
                missing_cell_count=prof["missing_cell_count"],
                date_range_start=prof["date_range_start"],
                date_range_end=prof["date_range_end"],
                data_quality_score=prof["data_quality_score"],
                mapping_confirmed=True,
                profile_json=prof["profile_json"],
            )
            db.add(sh)
            db.commit()
            db.refresh(sh)

            proc_path = save_processed_copy(prof["df_clean_headers"], biz.id, sh.id)
            sh.processed_path = proc_path

            cmap: Dict[str, str] = {}
            for cm in prof["columns"]:
                db.add(ColumnMapping(
                    sheet_id=sh.id,
                    original_name=cm["original_name"],
                    detected_dtype=cm["detected_dtype"],
                    suggested_concept=cm["suggested_concept"],
                    confirmed_concept=cm["confirmed_concept"],
                    custom_label=cm["custom_label"],
                    confidence=cm["confidence"],
                    reasoning=cm["reasoning"],
                    sample_values=cm["sample_values"],
                    missing_count=cm["missing_count"],
                    missing_pct=cm["missing_pct"],
                    unique_count=cm["unique_count"],
                    is_identifier=cm["is_identifier"],
                    stats_json=cm["stats_json"],
                ))
                if cm["confirmed_concept"] != "other" and cm["confirmed_concept"] not in cmap:
                    cmap[cm["confirmed_concept"]] = cm["original_name"]

            sh.validation_json = validate_sheet(prof["df_clean_headers"], cmap)
            db.commit()

        created.append(biz)
    return created
