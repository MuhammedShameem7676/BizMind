"""Generate a comprehensive multi-sheet INR Excel workbook exercising 100% of BizMind AI features."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd


def build_complete_test_workbook(out_path: Path) -> None:
    rng = np.random.default_rng(2026)
    end_dt = datetime(2026, 12, 20)
    start_dt = end_dt - timedelta(days=119)

    # 14 realistic Indian apparel/lifestyle SKUs (realistic INR ₹ prices!)
    catalog = [
        ("Cotton Kurta Classic", "Ethnic Wear", 1299.0, 620.0),
        ("Handloom Silk Saree", "Festive", 4850.0, 2450.0),
        ("Linen Formal Shirt", "Workwear", 1799.0, 860.0),
        ("Tapered Denim Jeans", "Bottomwear", 2199.0, 1080.0),
        ("Printed Cotton Dupatta", "Accessories", 699.0, 290.0),
        ("Merino Knit Sweater", "Winterwear", 2899.0, 1480.0),
        ("Chanderi Festive Stole", "Accessories", 950.0, 410.0),
        ("Khadi Nehru Jacket", "Ethnic Wear", 2499.0, 1180.0),
        ("Block Print Bed Sheet", "Home Textiles", 1650.0, 820.0),
        ("Organic Cotton Towel Set", "Home Textiles", 899.0, 440.0),
        ("Everyday Polo Tee", "Casuals", 799.0, 360.0),
        ("Relaxed Chino Trousers", "Bottomwear", 1899.0, 910.0),
        ("Embroidered Anarkali", "Festive", 3699.0, 1850.0),
        ("Canvas Tote Bag", "Accessories", 499.0, 210.0),
    ]
    sizes = ["S", "M", "L", "XL"]
    colors = ["Forest Green", "Ivory", "Indigo", "Maroon", "Charcoal"]
    clients = [f"CUST-{i:03d}" for i in range(1, 81)]

    # ---------- SHEET 1: Daily_Sales_Register ----------
    sales_rows = []
    bill_num = 10001
    for d in range(120):
        cur = start_dt + timedelta(days=d)
        weekend_mult = 1.35 if cur.weekday() >= 5 else 1.0
        festive_bump = 1.0 + 0.45 * np.exp(-((d - 72) ** 2) / 140.0)
        n_txns = int(rng.poisson(10 * weekend_mult * festive_bump))
        if d == 72:
            n_txns = 30  # Revenue spike anomaly (festive sale day)
        if d == 96:
            n_txns = 1   # Revenue drop anomaly

        for _ in range(max(1, n_txns)):
            item, cat, sp, cp = catalog[int(rng.integers(0, len(catalog)))]
            qty = int(rng.integers(1, 5))
            # Make ~30% of clients stop ordering after day 70 -> triggers RFM Inactive/Churn risk!
            cid_pool = clients[:54] if d > 70 else clients
            cid = cid_pool[int(rng.integers(0, len(cid_pool)))]
            sz = sizes[int(rng.choice([0, 1, 2, 3], p=[0.18, 0.35, 0.29, 0.18]))]
            clr = colors[int(rng.integers(0, len(colors)))]
            sales_rows.append({
                "bill_dt": cur.strftime("%Y-%m-%d"),
                "receipt_no": f"INV-{bill_num}",
                "client_ref": cid,
                "item_title": item,
                "dept_group": cat,
                "size": sz,
                "color": clr,
                "units_sold": qty,
                "unit_sp": sp,
                "unit_cp": cp,
                "gross_bill_amt": round(sp * qty, 2),
            })
            bill_num += 1

    # Inject 1 extreme bulk transaction outlier (tests IQR transaction anomaly)
    sales_rows.append({
        "bill_dt": (start_dt + timedelta(days=58)).strftime("%Y-%m-%d"),
        "receipt_no": f"INV-{bill_num}",
        "client_ref": "CUST-003",
        "item_title": "Handloom Silk Saree",
        "dept_group": "Festive",
        "size": "M",
        "color": "Maroon",
        "units_sold": 22,
        "unit_sp": 4850.0,
        "unit_cp": 2450.0,
        "gross_bill_amt": round(22 * 4850.0, 2),
    })
    bill_num += 1

    # Inject 3 negative refund records (tests Data Health negative-value warning)
    for off in (25, 63, 105):
        item, cat, sp, cp = catalog[off % len(catalog)]
        sales_rows.append({
            "bill_dt": (start_dt + timedelta(days=off)).strftime("%Y-%m-%d"),
            "receipt_no": f"REF-{bill_num}",
            "client_ref": f"CUST-0{(off % 9) + 1}",
            "item_title": item,
            "dept_group": cat,
            "size": "M",
            "color": "Ivory",
            "units_sold": -1,
            "unit_sp": sp,
            "unit_cp": cp,
            "gross_bill_amt": -sp,
        })
        bill_num += 1

    sales_df = pd.DataFrame(sales_rows)

    # Inject controlled impurities to test Data Cleaning & Restore Original
    # 1. Extra whitespace on 15 rows
    for idx in range(5, 20):
        sales_df.at[idx, "item_title"] = f"  {sales_df.at[idx, 'item_title']}  "
        sales_df.at[idx, "dept_group"] = f" {sales_df.at[idx, 'dept_group']} "
    # 2. Missing revenue on 8 rows (must NOT be silently zeroed)
    for idx in (40, 95, 160, 240, 310, 405, 520, 610):
        if idx < len(sales_df):
            sales_df.at[idx, "gross_bill_amt"] = np.nan
    # 3. Missing category on 6 rows
    for idx in (75, 145, 225, 330, 440, 550):
        if idx < len(sales_df):
            sales_df.at[idx, "dept_group"] = None
    # 4. 10 exact duplicate rows (tests duplicate detection & removal)
    dup_block = sales_df.iloc[200:210].copy()
    sales_df = pd.concat([sales_df, dup_block], ignore_index=True)

    # ---------- SHEET 2: Stock_And_Reorder ----------
    stockout_force = {"Cotton Kurta Classic": 14, "Handloom Silk Saree": 6, "Linen Formal Shirt": 12, "Everyday Polo Tee": 18}
    overstock_force = {"Canvas Tote Bag": 480, "Organic Cotton Towel Set": 420}
    inv_rows = []
    for item, cat, sp, cp in catalog:
        if item in stockout_force:
            soh = stockout_force[item]
        elif item in overstock_force:
            soh = overstock_force[item]
        else:
            soh = int(rng.integers(55, 145))
        inv_rows.append({
            "item_title": item,
            "dept_group": cat,
            "on_hand_qty": soh,
            "min_stock_lvl": 45 if cat in ("Ethnic Wear", "Casuals", "Workwear") else 30,
            "supplier_nm": f"Jaipur {cat.split()[0]} Mills",
            "lead_time_days": 5 if cat in ("Accessories", "Casuals") else 9,
            "unit_cp": cp,
            "waste_qty": round(float(rng.uniform(1.0, 9.5)), 1),
        })
    inv_df = pd.DataFrame(inv_rows)

    # ---------- SHEET 3: Business_Expenses (full 4-month span matching sales!) ----------
    exp_rows = []
    month_starts = [start_dt + timedelta(days=i * 30) for i in range(4)]
    for i, mdt in enumerate(month_starts):
        ds = mdt.strftime("%Y-%m-%d")
        exp_rows.extend([
            {"entry_date": ds, "cost_head": "Showroom Rent", "exp_amount": 185000.00},
            {"entry_date": ds, "cost_head": "Staff Salaries", "exp_amount": 320000.00},
            {"entry_date": ds, "cost_head": "Electricity & AC", "exp_amount": round(float(46000 + rng.normal(0, 3000)), 2)},
            {"entry_date": ds, "cost_head": "Delivery & Transport", "exp_amount": round(float(62000 + rng.normal(0, 4500)), 2)},
            {"entry_date": ds, "cost_head": "Packaging & Bags", "exp_amount": round(float(28000 + rng.normal(0, 2200)), 2)},
            {"entry_date": ds, "cost_head": "Digital Marketing", "exp_amount": round(float(55000 + rng.normal(0, 4000)), 2)},
        ])
    # Add closing-month expense date so date span aligns cleanly with end_dt
    exp_rows.append({"entry_date": end_dt.strftime("%Y-%m-%d"), "cost_head": "Packaging & Bags", "exp_amount": 14500.00})
    # Inject 1 clear expense spike anomaly (Electricity spike)
    exp_rows.append({"entry_date": (start_dt + timedelta(days=80)).strftime("%Y-%m-%d"), "cost_head": "Electricity & AC", "exp_amount": 138000.00})
    exp_df = pd.DataFrame(exp_rows)

    # ---------- SHEET 4: Production_And_Shifts ----------
    prod_rows = []
    batch_num = 5001
    for d in range(120):
        cur = start_dt + timedelta(days=d)
        if cur.weekday() == 6:  # Sunday closed — tests imputed_zero_days disclosure!
            continue
        item, cat, sp, cp = catalog[d % len(catalog)]
        out_q = int(rng.integers(24, 72))
        scrap_q = int(rng.integers(1, 7))
        hrs = round(float(rng.uniform(6.0, 9.5)), 1)
        prod_rows.append({
            "prod_dt": cur.strftime("%Y-%m-%d"),
            "batch_no": f"BATCH-{batch_num}",
            "item_title": item,
            "output_qty": out_q,
            "scrap_qty": scrap_q,
            "shift_hrs": hrs,
            "mat_cost": round(cp * out_q, 2),
        })
        batch_num += 1
    prod_df = pd.DataFrame(prod_rows)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        sales_df.to_excel(writer, sheet_name="Daily_Sales_Register", index=False)
        inv_df.to_excel(writer, sheet_name="Stock_And_Reorder", index=False)
        exp_df.to_excel(writer, sheet_name="Business_Expenses", index=False)
        prod_df.to_excel(writer, sheet_name="Production_And_Shifts", index=False)

    print(f"Generated: {out_path}")
    print(f"  Daily_Sales_Register : {len(sales_df)} rows ({sales_df.duplicated().sum()} dups, {sales_df.isna().sum().sum()} nulls)")
    print(f"  Stock_And_Reorder    : {len(inv_df)} rows")
    print(f"  Business_Expenses    : {len(exp_df)} rows")
    print(f"  Production_And_Shifts: {len(prod_df)} rows")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent.parent
    build_complete_test_workbook(root / "sample_data" / "BizMind_Complete_Test_Dataset.xlsx")
