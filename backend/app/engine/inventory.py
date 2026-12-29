from __future__ import annotations

from typing import Any, Dict, List

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.engine.analytics import (
    get_inventory_frames,
    get_primary_sales_frame,
    get_production_frames,
    load_business_frames,
    normalize_sales_df,
)
from app.engine.cache import business_data_version, get_or_compute
from app.engine.industry import INDUSTRY_PROFILES
from app.engine.ingestion import parse_numeric_series


def compute_inventory_optimization(
    db: Session,
    business_id: str,
    industry: str = "retail",
    default_lead_time_days: int = 7,
    service_level_z: float = 1.65,  # ~95% service level
    target_cover_days: int = 21,
) -> Dict[str, Any]:
    ver = business_data_version(db, business_id)
    return get_or_compute(
        ("inventory", business_id, ver, industry, default_lead_time_days, service_level_z, target_cover_days),
        lambda: _compute_inventory_optimization_uncached(
            db, business_id, industry, default_lead_time_days, service_level_z, target_cover_days
        ),
    )


def _compute_inventory_optimization_uncached(
    db: Session,
    business_id: str,
    industry: str = "retail",
    default_lead_time_days: int = 7,
    service_level_z: float = 1.65,  # ~95% service level
    target_cover_days: int = 21,
) -> Dict[str, Any]:
    frames = load_business_frames(db, business_id)
    inv_frames = get_inventory_frames(frames)
    prod_frames = get_production_frames(frames)
    sales_frame = get_primary_sales_frame(frames)

    resource_label = INDUSTRY_PROFILES.get(industry, INDUSTRY_PROFILES["other"])["resource_label"]

    # Build unbiased daily demand map across the FULL calendar span (zero-demand days included)
    demand_by_item: Dict[str, Dict[str, float]] = {}
    if sales_frame and sales_frame.concept_map.get("product"):
        sdf = normalize_sales_df(sales_frame)
        if sdf["_date"].notna().any() and sdf["_quantity"].notna().any():
            min_dt = sdf["_date"].min().floor("D")
            max_dt = sdf["_date"].max().floor("D")
            full_cal = pd.date_range(min_dt, max_dt, freq="D")
            days_span = max(1, len(full_cal))
            daily_grp = (
                sdf.dropna(subset=["_date", "_product", "_quantity"])
                .groupby(["_product", sdf["_date"].dt.floor("D")])["_quantity"]
                .sum()
                .reset_index()
            )
            for prod, grp in daily_grp.groupby("_product"):
                # Reindex over full calendar so avg_daily and std_daily share the exact same N=days_span
                s_full = grp.set_index("_date")["_quantity"].reindex(full_cal, fill_value=0.0)
                total_q = float(s_full.sum())
                avg_daily = float(s_full.mean())
                std_daily = float(s_full.std(ddof=1)) if len(s_full) > 1 else avg_daily * 0.3
                demand_by_item[str(prod).strip().lower()] = {
                    "avg_daily": avg_daily,
                    "std_daily": std_daily,
                    "total_sold": total_q,
                    "days_span": float(days_span),
                }

    items: List[Dict[str, Any]] = []
    stockout_risks = 0
    overstock_risks = 0
    healthy_count = 0
    sources: List[str] = []

    if inv_frames:
        inf = inv_frames[0]
        sources.append(f"{inf.filename} · {inf.sheet_name}")
        cm = inf.concept_map
        df = inf.df.copy()

        item_col = cm.get("product") or cm.get("product_category")
        stock_col = cm.get("stock_quantity")
        reorder_col = cm.get("reorder_level")
        lt_col = cm.get("lead_time_days")
        cost_col = cm.get("purchase_cost")
        sup_col = cm.get("supplier")
        waste_col = cm.get("wastage")

        for idx, row in df.iterrows():
            name = str(row[item_col]).strip() if item_col and pd.notna(row[item_col]) else f"Item {idx + 1}"
            stock = float(parse_numeric_series(pd.Series([row[stock_col]])).iloc[0]) if stock_col and pd.notna(row[stock_col]) else 0.0
            if np.isnan(stock):
                stock = 0.0
            reorder_raw = float(parse_numeric_series(pd.Series([row[reorder_col]])).iloc[0]) if reorder_col and pd.notna(row[reorder_col]) else None
            lt = float(parse_numeric_series(pd.Series([row[lt_col]])).iloc[0]) if lt_col and pd.notna(row[lt_col]) else float(default_lead_time_days)
            if lt is None or np.isnan(lt) or lt <= 0:
                lt = float(default_lead_time_days)
            unit_cost = float(parse_numeric_series(pd.Series([row[cost_col]])).iloc[0]) if cost_col and pd.notna(row[cost_col]) else None
            supplier = str(row[sup_col]) if sup_col and pd.notna(row[sup_col]) else None
            waste = float(parse_numeric_series(pd.Series([row[waste_col]])).iloc[0]) if waste_col and pd.notna(row[waste_col]) else None

            dm = demand_by_item.get(name.lower())
            if dm:
                avg_daily = dm["avg_daily"]
                std_daily = dm["std_daily"]
                demand_source = "sales_history"
            elif reorder_raw and reorder_raw > 0:
                avg_daily = reorder_raw / max(lt, 1.0)
                std_daily = avg_daily * 0.25
                demand_source = "estimated_from_reorder_level"
            else:
                avg_daily = 0.0
                std_daily = 0.0
                demand_source = "unavailable"

            safety_stock = round(service_level_z * std_daily * np.sqrt(lt), 1)
            calc_rop = round(avg_daily * lt + safety_stock, 1)
            effective_rop = round(reorder_raw, 1) if (reorder_raw is not None and not np.isnan(reorder_raw)) else calc_rop
            days_left = round(stock / avg_daily, 1) if avg_daily > 0 else None

            # Turnover estimate (annualized)
            annual_demand = avg_daily * 365.0
            turnover = round(annual_demand / stock, 2) if (stock > 0 and avg_daily > 0) else None

            # Target lead-time + cover days + safety stock
            target_stock = avg_daily * (lt + float(target_cover_days)) + safety_stock
            suggested_qty = int(max(0, round(target_stock - stock))) if (stock <= effective_rop or (days_left is not None and days_left < lt + 5)) else 0

            if stock <= 0 or (days_left is not None and days_left <= lt) or stock < effective_rop:
                status = "stockout_risk"
                stockout_risks += 1
            elif (days_left is not None and days_left > 90) or (effective_rop > 0 and stock > effective_rop * 4.5):
                status = "overstock_risk"
                overstock_risks += 1
            else:
                status = "healthy"
                healthy_count += 1

            items.append({
                "item": name,
                "supplier": supplier,
                "current_stock": round(stock, 1),
                "reorder_point": effective_rop,
                "calculated_rop": calc_rop,
                "safety_stock": safety_stock,
                "lead_time_days": int(lt),
                "avg_daily_demand": round(avg_daily, 2),
                "demand_source": demand_source,
                "days_of_stock_remaining": days_left,
                "inventory_turnover": turnover,
                "suggested_order_qty": suggested_qty,
                "estimated_order_cost": round(suggested_qty * unit_cost, 2) if (unit_cost is not None and not np.isnan(unit_cost) and suggested_qty > 0) else None,
                "wastage": round(waste, 2) if (waste is not None and not np.isnan(waste)) else None,
                "status": status,
                "formula": f"ROP=({avg_daily:.2f}×{int(lt)}d)+SS({safety_stock}) | Target={int(lt)}+{target_cover_days}d cover+SS",
            })

        items.sort(key=lambda x: (0 if x["status"] == "stockout_risk" else (1 if x["status"] == "overstock_risk" else 2), x["days_of_stock_remaining"] if x["days_of_stock_remaining"] is not None else 9999))

    # Production / Operations / Restaurant wastage summary
    ops_summary: Dict[str, Any] = {}
    if prod_frames:
        pf = prod_frames[0]
        sources.append(f"{pf.filename} · {pf.sheet_name}")
        cm = pf.concept_map
        pdf = pf.df.copy()
        if "production_quantity" in cm:
            pq = parse_numeric_series(pdf[cm["production_quantity"]])
            ops_summary["total_production_output"] = round(float(pq.sum()), 2)
            ops_summary["avg_batch_output"] = round(float(pq.mean()), 2)
        if "working_hours" in cm:
            wh = parse_numeric_series(pdf[cm["working_hours"]])
            ops_summary["total_working_hours"] = round(float(wh.sum()), 2)
            if "production_quantity" in cm and wh.sum() > 0:
                pq = parse_numeric_series(pdf[cm["production_quantity"]])
                ops_summary["output_per_hour"] = round(float(pq.sum() / wh.sum()), 2)
        if "wastage" in cm:
            wt = parse_numeric_series(pdf[cm["wastage"]])
            ops_summary["total_wastage"] = round(float(wt.sum()), 2)
            if "production_quantity" in cm:
                pq = parse_numeric_series(pdf[cm["production_quantity"]])
                total_out = float(pq.sum() + wt.sum())
                ops_summary["wastage_rate_pct"] = round(float(wt.sum() / total_out * 100.0), 2) if total_out > 0 else 0.0
            if "product" in cm:
                wdf = pd.DataFrame({
                    "item": pdf[cm["product"]].astype(str),
                    "wastage": wt,
                }).dropna()
                top_w = wdf.groupby("item")["wastage"].sum().sort_values(ascending=False).head(8)
                ops_summary["top_wastage_items"] = [{"item": str(k), "wastage": round(float(v), 2)} for k, v in top_w.items()]

    if not items and not ops_summary:
        return {
            "available": False,
            "resource_label": resource_label,
            "reason": "No inventory, stock, wastage, working-hours, or production datasets found.",
            "missing_data": ["Stock Quantity", "Reorder Level", "or Wastage / Production Output"],
            "items": [],
            "operations_summary": {},
        }

    return {
        "available": True,
        "resource_label": resource_label,
        "industry": industry,
        "sources": list(dict.fromkeys(sources)),
        "methodology": (
            f"Safety Stock = Z({service_level_z}) × σ_daily × √LeadTime (full calendar days incl. zero-sale days, ddof=1). "
            f"ROP = (Avg Daily Demand × LeadTime) + Safety Stock. "
            f"Order Qty targets LeadTime + {target_cover_days} days cover + Safety Stock − Current Stock."
        ),
        "summary": {
            "total_items": len(items),
            "stockout_risks": stockout_risks,
            "overstock_risks": overstock_risks,
            "healthy_items": healthy_count,
            "total_suggested_order_cost": round(sum(i["estimated_order_cost"] or 0.0 for i in items), 2),
        },
        "items": items,
        "operations_summary": ops_summary,
    }
