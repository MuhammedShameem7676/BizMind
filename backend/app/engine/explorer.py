from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.engine.analytics import (
    _normalize_sales_cached,
    apply_date_filter,
    get_expense_frames,
    get_inventory_frames,
    get_primary_sales_frame,
    get_production_frames,
    list_sales_candidate_sheets,
    load_business_frames,
    normalize_expense_df,
)
from app.engine.cache import business_data_version, get_or_compute
from app.engine.customers import compute_customer_intelligence
from app.engine.inventory import compute_inventory_optimization


def _f(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        fv = float(v)
        if np.isnan(fv) or np.isinf(fv):
            return None
        return round(fv, 2)
    except Exception:
        return None


def get_dynamic_filters(db: Session, business_id: str, sheet_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Discover filterable dimensions dynamically from the uploaded dataset's actual columns.
    Never hardcodes supermarket-specific filters.
    """
    ver = business_data_version(db, business_id)
    return get_or_compute(
        ("dynamic_filters", business_id, ver, sheet_id),
        lambda: _get_dynamic_filters_uncached(db, business_id, sheet_id),
    )


def _get_dynamic_filters_uncached(db: Session, business_id: str, sheet_id: Optional[str] = None) -> Dict[str, Any]:
    frames = load_business_frames(db, business_id)
    sf = get_primary_sales_frame(frames, sheet_id=sheet_id) or (get_production_frames(frames)[0] if get_production_frames(frames) else None)
    if not sf:
        return {"has_filters": False, "source": None, "date_range": None, "dimensions": []}

    df, _ = _normalize_sales_cached(sf, frames)
    cm = sf.concept_map

    # Date span
    date_range = None
    if df["_date"].notna().any():
        date_range = {
            "start": df["_date"].min().strftime("%Y-%m-%d"),
            "end": df["_date"].max().strftime("%Y-%m-%d"),
        }

    dimensions: List[Dict[str, Any]] = []
    seen_cols = set()

    # Priority semantic concepts first (fast raw value_counts — no 541k Python str loops!)
    label_map = {
        "product_category": "Category",
        "product": "Product / Item",
        "size": "Size",
        "color": "Color / Shade",
        "supplier": "Supplier",
        "employee_id": "Employee",
        "customer_id": "Customer",
    }
    for concept in ("product_category", "product", "size", "color", "supplier", "employee_id", "customer_id"):
        col = cm.get(concept)
        if not col or col not in sf.df.columns or col in seen_cols:
            continue
        vc_counts = sf.df[col].value_counts(dropna=True)
        uniq = int(len(vc_counts))
        if uniq < 2:
            continue
        top_vals = vc_counts.head(40)
        dimensions.append({
            "column": col,
            "concept": concept,
            "label": label_map.get(concept, col),
            "unique_count": uniq,
            "options": [{"value": str(k).strip(), "count": int(v)} for k, v in top_vals.items() if str(k).strip()],
        })
        seen_cols.add(col)

    # Auto-discover unmapped low-cardinality text dimensions (e.g., Location, Channel, Machine, Factory!)
    for col in sf.df.columns:
        if col in seen_cols or col in cm.values():
            continue
        s = sf.df[col]
        if not (pd.api.types.is_string_dtype(s) or s.dtype == object):
            continue
        vc_counts = s.value_counts(dropna=True)
        uniq = int(len(vc_counts))
        if 2 <= uniq <= 40:
            top_vals = vc_counts.head(30)
            dimensions.append({
                "column": col,
                "concept": "custom_dimension",
                "label": col.replace("_", " ").title(),
                "unique_count": uniq,
                "options": [{"value": str(k).strip(), "count": int(v)} for k, v in top_vals.items() if str(k).strip()],
            })
            seen_cols.add(col)
        if len(dimensions) >= 8:
            break

    return {
        "has_filters": bool(dimensions or date_range),
        "source": f"{sf.filename} · {sf.sheet_name}",
        "date_range": date_range,
        "dimensions": dimensions,
    }


def compute_command_centre(
    db: Session,
    business_id: str,
    industry: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    granularity: str = "daily",
    filters: Optional[Dict[str, List[str]]] = None,
    sheet_id: Optional[str] = None,
) -> Dict[str, Any]:
    ver = business_data_version(db, business_id)
    filt_sig = tuple(sorted((k, tuple(sorted(v))) for k, v in (filters or {}).items() if v))
    key = ("command_centre_v3", business_id, ver, industry, start_date, end_date, granularity, filt_sig, sheet_id)
    return get_or_compute(
        key,
        lambda: _compute_command_centre_uncached(db, business_id, industry, start_date, end_date, granularity, filters or {}, sheet_id),
    )


def _compute_command_centre_uncached(
    db: Session,
    business_id: str,
    industry: str,
    start_date: Optional[str],
    end_date: Optional[str],
    granularity: str,
    filters: Dict[str, List[str]],
    sheet_id: Optional[str] = None,
) -> Dict[str, Any]:
    frames = load_business_frames(db, business_id)
    if not frames:
        return {"has_data": False, "available_charts": [], "overview_metrics": [], "sales_sheet_options": []}

    sales_options = list_sales_candidate_sheets(frames)
    sf = get_primary_sales_frame(frames, sheet_id=sheet_id)
    eframes = get_expense_frames(frames)
    pframes = get_production_frames(frames)
    iframes = get_inventory_frames(frames)

    available_charts: List[Dict[str, str]] = []
    warnings: List[str] = []

    if not sf:
        # Handle production-only businesses gracefully
        return {
            "has_data": bool(pframes or eframes),
            "source": f"{pframes[0].filename} · {pframes[0].sheet_name}" if pframes else None,
            "sales_sheet_options": sales_options,
            "active_sheet_id": None,
            "overview_metrics": [],
            "available_charts": [],
            "warnings": ["Map a Revenue column (or Selling Price + Quantity) to unlock full Sales Command Centre visualizations."],
        }

    sdf_all, dup_rows = _normalize_sales_cached(sf, frames)
    if dup_rows > 0:
        warnings.append(f"{dup_rows} exact duplicate row(s) detected in '{sf.sheet_name}' (preserved; clean in Data & Mapping if desired).")

    # Apply dynamic column multi-select filters FIRST
    df_f = sdf_all
    active_filter_count = 0
    for col, vals in filters.items():
        if not vals or col not in df_f.columns:
            continue
        clean_vals = {str(v).strip() for v in vals if str(v).strip()}
        if clean_vals:
            df_f = df_f[df_f[col].astype(str).str.strip().isin(clean_vals)]
            active_filter_count += len(clean_vals)

    # Apply date window
    df_f = apply_date_filter(df_f, start_date, end_date)
    total_filtered_rows = int(len(df_f))

    # Previous period comparison window (equal length right before current window!)
    df_prev = pd.DataFrame()
    valid_dt = df_f["_date"].dropna()
    date_min = valid_dt.min().strftime("%Y-%m-%d") if len(valid_dt) > 0 else None
    date_max = valid_dt.max().strftime("%Y-%m-%d") if len(valid_dt) > 0 else None
    if len(valid_dt) > 0:
        dmin = valid_dt.min()
        dmax = valid_dt.max()
        span_days = max(1, (dmax - dmin).days + 1)
        prev_start = dmin - pd.Timedelta(days=span_days)
        prev_end = dmin - pd.Timedelta(days=1)
        base_for_prev = sdf_all
        for col, vals in filters.items():
            if vals and col in base_for_prev.columns:
                clean_vals = {str(v).strip() for v in vals if str(v).strip()}
                if clean_vals:
                    base_for_prev = base_for_prev[base_for_prev[col].astype(str).str.strip().isin(clean_vals)]
        df_prev = base_for_prev[(base_for_prev["_date"] >= prev_start) & (base_for_prev["_date"] <= prev_end)]

    def _pct_delta(cur: Optional[float], prev: Optional[float]) -> Optional[float]:
        if cur is None or prev is None or prev == 0:
            return None
        return round((cur - prev) / abs(prev) * 100.0, 1)

    # ---------- EXPENSES ----------
    total_exp: Optional[float] = None
    expense_treemap: List[Dict[str, Any]] = []
    if eframes:
        all_e = pd.concat([apply_date_filter(normalize_expense_df(ef), start_date, end_date) for ef in eframes], ignore_index=True)
        if all_e["_expense_amount"].notna().any():
            total_exp = _f(all_e["_expense_amount"].sum(min_count=1))
            eg = all_e.groupby("_expense_category", as_index=False)["_expense_amount"].sum().sort_values("_expense_amount", ascending=False)
            for _, r in eg.iterrows():
                amt = _f(r["_expense_amount"]) or 0.0
                expense_treemap.append({
                    "name": str(r["_expense_category"]),
                    "value": amt,
                    "share_pct": round(amt / total_exp * 100.0, 1) if total_exp else 0.0,
                })
            if expense_treemap:
                available_charts.append({"id": "expense_treemap", "label": "Expense Treemap", "group": "Financial"})

    # ---------- OVERVIEW EDITORIAL METRICS (WITH PREVIOUS PERIOD + SPARKLINES) ----------
    rev = _f(df_f["_revenue"].sum(min_count=1)) if df_f["_revenue"].notna().any() else None
    prev_rev = _f(df_prev["_revenue"].sum(min_count=1)) if len(df_prev) > 0 and df_prev["_revenue"].notna().any() else None
    cogs = _f(df_f["_cost"].sum(min_count=1)) if df_f["_cost"].notna().any() else None
    gp = round(rev - cogs, 2) if (rev is not None and cogs is not None) else None
    prev_cogs = _f(df_prev["_cost"].sum(min_count=1)) if len(df_prev) > 0 and df_prev["_cost"].notna().any() else None
    prev_gp = round(prev_rev - prev_cogs, 2) if (prev_rev is not None and prev_cogs is not None) else None
    net_profit = round((gp if gp is not None else rev) - total_exp, 2) if (rev is not None and total_exp is not None) else None

    if sf.concept_map.get("transaction_id"):
        txns = int(df_f["_transaction_id"].dropna().nunique())
        prev_txns = int(df_prev["_transaction_id"].dropna().nunique()) if len(df_prev) > 0 else None
    elif sf.concept_map.get("order_id"):
        txns = int(df_f["_order_id"].dropna().nunique())
        prev_txns = int(df_prev["_order_id"].dropna().nunique()) if len(df_prev) > 0 else None
    else:
        txns = int(len(df_f))
        prev_txns = int(len(df_prev)) if len(df_prev) > 0 else None

    aov = round(rev / txns, 2) if (rev is not None and txns > 0) else None
    prev_aov = round(prev_rev / prev_txns, 2) if (prev_rev is not None and prev_txns and prev_txns > 0) else None
    units = _f(df_f["_quantity"].sum(min_count=1)) if df_f["_quantity"].notna().any() else None
    prev_units = _f(df_prev["_quantity"].sum(min_count=1)) if len(df_prev) > 0 and df_prev["_quantity"].notna().any() else None
    cust_cnt = int(df_f["_customer_id"].dropna().nunique()) if sf.concept_map.get("customer_id") else None
    prev_cust = int(df_prev["_customer_id"].dropna().nunique()) if (len(df_prev) > 0 and sf.concept_map.get("customer_id")) else None

    # ---------- TIME-SERIES + CUMULATIVE + SPARKLINE (aggregate daily FIRST — 1000x faster!) ----------
    trends: List[Dict[str, Any]] = []
    daily_agg_fast = pd.DataFrame()
    if df_f["_date"].notna().any() and df_f["_revenue"].notna().any():
        valid_dt_mask = df_f["_date"].notna()
        tdf = pd.DataFrame({
            "_day": df_f["_date"].values[valid_dt_mask].astype("datetime64[D]"),
            "_revenue": df_f["_revenue"].values[valid_dt_mask],
            "_cost": df_f["_cost"].values[valid_dt_mask] if df_f["_cost"].notna().any() else np.nan,
            "_quantity": df_f["_quantity"].values[valid_dt_mask] if df_f["_quantity"].notna().any() else np.nan,
        })
        daily_agg_fast = tdf.groupby("_day", as_index=False).agg(
            revenue=("_revenue", "sum"),
            cost=("_cost", lambda s: s.sum(min_count=1)),
            quantity=("_quantity", lambda s: s.sum(min_count=1)),
            orders=("_revenue", "count"),
        ).sort_values("_day")

        if granularity == "weekly":
            wk_s = pd.to_datetime(daily_agg_fast["_day"]).dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d")
            agg = daily_agg_fast.assign(_period=wk_s).groupby("_period", as_index=False).agg(
                revenue=("revenue", "sum"),
                cost=("cost", lambda s: s.sum(min_count=1)),
                quantity=("quantity", lambda s: s.sum(min_count=1)),
                orders=("orders", "sum"),
            ).sort_values("_period")
        elif granularity == "monthly":
            m_s = pd.to_datetime(daily_agg_fast["_day"]).dt.strftime("%Y-%m")
            agg = daily_agg_fast.assign(_period=m_s).groupby("_period", as_index=False).agg(
                revenue=("revenue", "sum"),
                cost=("cost", lambda s: s.sum(min_count=1)),
                quantity=("quantity", lambda s: s.sum(min_count=1)),
                orders=("orders", "sum"),
            ).sort_values("_period")
        else:
            agg = daily_agg_fast.assign(_period=pd.to_datetime(daily_agg_fast["_day"]).dt.strftime("%Y-%m-%d"))

        cum_rev = 0.0
        for _, r in agg.iterrows():
            rv = _f(r["revenue"]) or 0.0
            cv = _f(r["cost"])
            cum_rev += rv
            trends.append({
                "period": str(r["_period"]),
                "revenue": rv,
                "cumulative_revenue": round(cum_rev, 2),
                "gross_profit": round(rv - cv, 2) if cv is not None else None,
                "quantity": _f(r["quantity"]),
                "orders": int(r["orders"]),
            })
        available_charts.append({"id": "revenue_trend", "label": "Revenue & Cumulative Trend", "group": "Sales"})

    spark = [{"v": t["revenue"]} for t in trends[-14:]]
    gp_spark = [{"v": t["gross_profit"] or 0} for t in trends[-14:]]

    # ---------- WATERFALL (REVENUE -> COGS -> GROSS PROFIT -> OPEX -> NET PROFIT) ----------
    waterfall: List[Dict[str, Any]] = []
    if rev is not None:
        running = rev
        waterfall.append({"step": "Revenue", "base": 0, "value": rev, "display": rev, "type": "total"})
        if cogs is not None:
            running = round(running - cogs, 2)
            waterfall.append({"step": "− COGS", "base": max(0, running), "value": cogs, "display": -cogs, "type": "negative"})
            waterfall.append({"step": "Gross Profit", "base": 0, "value": max(0, running), "display": gp, "type": "subtotal"})
        if total_exp is not None:
            after_opex = round(running - total_exp, 2)
            waterfall.append({"step": "− OpEx", "base": max(0, after_opex), "value": total_exp, "display": -total_exp, "type": "negative"})
            waterfall.append({"step": "Net Profit", "base": 0 if after_opex >= 0 else after_opex, "value": abs(after_opex), "display": after_opex, "type": "final_pos" if after_opex >= 0 else "final_neg"})
        if len(waterfall) >= 3:
            available_charts.append({"id": "revenue_waterfall", "label": "Revenue → Profit Waterfall", "group": "Financial"})

    # ---------- CATEGORY TREEMAP ----------
    category_treemap: List[Dict[str, Any]] = []
    if sf.concept_map.get("product_category") and df_f["_revenue"].notna().any():
        cats = (
            df_f.assign(_c=df_f["_product_category"].fillna("Uncategorized"))
            .groupby("_c", as_index=False)["_revenue"]
            .sum()
            .sort_values("_revenue", ascending=False)
            .head(14)
        )
        for _, r in cats.iterrows():
            val = _f(r["_revenue"]) or 0.0
            if val > 0:
                category_treemap.append({
                    "name": str(r["_c"]),
                    "value": val,
                    "share_pct": round(val / rev * 100.0, 1) if rev and rev > 0 else 0.0,
                })
        if category_treemap:
            available_charts.append({"id": "category_treemap", "label": "Category Treemap", "group": "Products"})

    # ---------- PARETO (80/20) + SCATTER/BUBBLE (PRICE VS VOLUME VS PROFIT) ----------
    pareto_products: List[Dict[str, Any]] = []
    price_volume_scatter: List[Dict[str, Any]] = []
    if sf.concept_map.get("product") and df_f["_revenue"].notna().any():
        pg = (
            df_f.assign(_p=df_f["_product"].fillna("Unknown"))
            .groupby("_p", as_index=False)
            .agg(
                revenue=("_revenue", "sum"),
                cost=("_cost", lambda s: s.sum(min_count=1)),
                quantity=("_quantity", lambda s: s.sum(min_count=1)),
                orders=("_revenue", "count"),
            )
            .sort_values("revenue", ascending=False)
        )
        total_p_rev = float(pg["revenue"].sum()) or 1.0
        cum_pct = 0.0
        for _, r in pg.head(15).iterrows():
            rv = _f(r["revenue"]) or 0.0
            cv = _f(r["cost"])
            qv = _f(r["quantity"]) or 0.0
            cum_pct += rv / total_p_rev * 100.0
            pareto_products.append({
                "product": str(r["_p"]),
                "revenue": rv,
                "cumulative_pct": round(min(100.0, cum_pct), 1),
                "gross_profit": round(rv - cv, 2) if cv is not None else None,
                "quantity": qv if qv > 0 else None,
                "orders": int(r["orders"]),
            })
        if pareto_products:
            available_charts.append({"id": "pareto_products", "label": "80/20 Pareto Curve", "group": "Products"})

        if df_f["_quantity"].notna().any():
            for _, r in pg.head(28).iterrows():
                rv = float(r["revenue"] or 0.0)
                qv = float(r["quantity"] or 0.0)
                cv = _f(r["cost"])
                if qv > 0 and rv > 0:
                    price_volume_scatter.append({
                        "product": str(r["_p"]),
                        "avg_price": round(rv / qv, 2),
                        "quantity": round(qv, 1),
                        "revenue": round(rv, 2),
                        "profit": round(rv - cv, 2) if cv is not None else None,
                    })
            if len(price_volume_scatter) >= 3:
                available_charts.append({"id": "price_volume_scatter", "label": "Price vs Volume Bubble", "group": "Products"})

    # ---------- DAY-OF-WEEK ACTIVITY HEATMAP (computed from ~300 daily rows!) ----------
    weekday_heatmap: List[Dict[str, Any]] = []
    weekday_summary: List[Dict[str, Any]] = []
    if not daily_agg_fast.empty:
        hdf = daily_agg_fast[["_day", "revenue"]].copy()
        dt_idx = pd.to_datetime(hdf["_day"])
        hdf["_dow"] = dt_idx.dt.dayofweek
        hdf["_week"] = dt_idx.dt.to_period("W").dt.start_time.dt.strftime("%b %d")
        dow_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        ws = hdf.groupby("_dow")["revenue"].mean()
        for d in range(7):
            weekday_summary.append({"day": dow_names[d], "avg_revenue": round(float(ws.get(d, 0.0)), 2)})

        recent_weeks = list(dict.fromkeys(hdf["_week"].tolist()))[-10:]
        mat = hdf[hdf["_week"].isin(recent_weeks)].groupby(["_week", "_dow"])["revenue"].sum().to_dict()
        for w in recent_weeks:
            for d in range(7):
                weekday_heatmap.append({
                    "week": w,
                    "day": dow_names[d],
                    "day_idx": d,
                    "revenue": round(float(mat.get((w, d), 0.0)), 2),
                })
        if weekday_heatmap:
            available_charts.append({"id": "weekday_heatmap", "label": "Sales Activity Heatmap", "group": "Sales"})

    # ---------- VARIANT MATRIX (SIZE × COLOR) ----------
    variant_matrix: List[Dict[str, Any]] = []
    if sf.concept_map.get("size") or sf.concept_map.get("color"):
        vdf = df_f.copy()
        if sf.concept_map.get("size") and sf.concept_map.get("color"):
            vdf["_v"] = vdf["_size"].fillna("N/A").astype(str) + " · " + vdf["_color"].fillna("N/A").astype(str)
        elif sf.concept_map.get("size"):
            vdf["_v"] = "Size " + vdf["_size"].fillna("N/A").astype(str)
        else:
            vdf["_v"] = vdf["_color"].fillna("N/A").astype(str)
        vg = vdf.groupby("_v", as_index=False)["_revenue"].sum().sort_values("_revenue", ascending=False).head(12)
        variant_matrix = [{"variant": str(r["_v"]), "revenue": _f(r["_revenue"]) or 0.0} for _, r in vg.iterrows()]
        if variant_matrix:
            available_charts.append({"id": "variant_matrix", "label": "Variant Demand", "group": "Industry"})

    # ---------- CUSTOMER, INVENTORY, PRODUCTION SNAPSHOTS ----------
    cust_snap = None
    if sf.concept_map.get("customer_id"):
        cu = compute_customer_intelligence(db, business_id)
        if cu.get("available"):
            cust_snap = {"summary": cu["summary"], "segments": cu["segments"]}
            available_charts.append({"id": "customer_segments", "label": "Customer Segments", "group": "Customers"})

    inv_snap = None
    if iframes:
        inv = compute_inventory_optimization(db, business_id, industry=industry)
        if inv.get("available") and inv.get("items"):
            inv_snap = {"summary": inv["summary"], "items": inv["items"][:12]}
            available_charts.append({"id": "stock_risk_matrix", "label": "Stock vs Demand Matrix", "group": "Operations"})

    prod_snap = None
    if pframes:
        pf = pframes[0]
        if "production_quantity" in pf.concept_map and "date" in pf.concept_map:
            from app.engine.ingestion import parse_numeric_series
            pdf = pf.df.copy()
            pdf["_d"] = pd.to_datetime(pdf[pf.concept_map["date"]], errors="coerce")
            pdf["_out"] = parse_numeric_series(pdf[pf.concept_map["production_quantity"]])
            pdf["_scr"] = parse_numeric_series(pdf[pf.concept_map["wastage"]]) if "wastage" in pf.concept_map else 0.0
            pdf_valid = pdf.dropna(subset=["_d"]).copy()
            pdf_valid["_m"] = pdf_valid["_d"].dt.strftime("%Y-%m")
            pg = pdf_valid.groupby("_m", as_index=False).agg(output=("_out", "sum"), scrap=("_scr", "sum")).sort_values("_m")
            prod_snap = [{"period": str(r["_m"]), "output": _f(r["output"]) or 0.0, "scrap": _f(r["scrap"]) or 0.0} for _, r in pg.iterrows()]
            if prod_snap:
                available_charts.append({"id": "production_efficiency", "label": "Production vs Scrap", "group": "Operations"})

    other_with_cost = [o["sheet_name"] for o in sales_options if o["sheet_id"] != sf.sheet_id and o.get("has_cost")]
    gp_missing_reason = (
        f"'{sf.sheet_name}' has no Purchase Cost / COGS column. "
        + (
            f"Switch to '{other_with_cost[0]}' above to view Gross Profit, or add a Unit_Cost_INR column to '{sf.sheet_name}' / Product_Master."
            if other_with_cost
            else f"Add a Unit_Cost_INR (or COGS) column to '{sf.sheet_name}' or Product_Master to compute Gross Profit & Margin %."
        )
    )

    overview_metrics = [
        {
            "key": "revenue",
            "label": "Total Revenue",
            "value": rev,
            "previous_value": prev_rev,
            "delta_pct": _pct_delta(rev, prev_rev),
            "is_currency": True,
            "available": rev is not None,
            "reason": None if rev is not None else "Map a Revenue column to calculate total sales.",
            "explanation": "Total sales income recorded across your filtered dataset before subtracting product or running costs.",
            "sparkline": spark,
        },
        {
            "key": "gross_profit",
            "label": "Gross Profit",
            "value": gp,
            "previous_value": prev_gp,
            "delta_pct": _pct_delta(gp, prev_gp),
            "sublabel": f"{gp / rev * 100:.1f}% margin" if (gp is not None and rev and rev > 0) else None,
            "is_currency": True,
            "available": gp is not None,
            "reason": None if gp is not None else gp_missing_reason,
            "explanation": "Revenue left after subtracting direct product costs (COGS) — before rent, salaries, and overhead.",
            "sparkline": gp_spark if gp is not None else [],
        },
        {
            "key": "net_profit",
            "label": "Net Profit" if gp is not None else "Operating Surplus (no COGS)",
            "value": net_profit,
            "previous_value": None,
            "delta_pct": None,
            "sublabel": f"{net_profit / rev * 100:.1f}% {'net margin' if gp is not None else 'of revenue'}" if (net_profit is not None and rev and rev > 0) else None,
            "is_currency": True,
            "available": net_profit is not None,
            "reason": None if net_profit is not None else "Upload an Expenses sheet (plus COGS) to calculate Net Profit.",
            "explanation": (
                "Your actual take-home bottom line after both direct product costs and operating expenses."
                if gp is not None
                else "Revenue minus operating expenses only — direct product cost (COGS) is missing from the active sheet, so this is NOT true Net Profit."
            ),
            "sparkline": [],
        },
        {
            "key": "expenses",
            "label": "Operating Expenses",
            "value": total_exp,
            "previous_value": None,
            "delta_pct": None,
            "is_currency": True,
            "available": total_exp is not None,
            "reason": None if total_exp is not None else "Upload an Expenses sheet to track rent, salaries, and overhead.",
            "explanation": "Total running costs recorded separately from direct product costs.",
            "sparkline": [],
        },
        {
            "key": "transactions",
            "label": "Transactions",
            "value": txns,
            "previous_value": prev_txns,
            "delta_pct": _pct_delta(txns, prev_txns),
            "is_currency": False,
            "available": True,
            "explanation": "Count of distinct receipts/order IDs (or rows if no transaction ID is mapped).",
            "sparkline": [],
        },
        {
            "key": "aov",
            "label": "Avg Order Value",
            "value": aov,
            "previous_value": prev_aov,
            "delta_pct": _pct_delta(aov, prev_aov),
            "is_currency": True,
            "available": aov is not None,
            "reason": None if aov is not None else "Requires Revenue and Transactions.",
            "explanation": "Average rupee amount spent per customer order or receipt.",
            "sparkline": [],
        },
        {
            "key": "units",
            "label": "Units Sold",
            "value": units,
            "previous_value": prev_units,
            "delta_pct": _pct_delta(units, prev_units),
            "is_currency": False,
            "available": units is not None,
            "reason": None if units is not None else "Map a Quantity column to count units sold.",
            "explanation": "Total item quantity sold across filtered sales records.",
            "sparkline": [],
        },
        {
            "key": "customers",
            "label": "Customers",
            "value": cust_cnt,
            "previous_value": prev_cust,
            "delta_pct": _pct_delta(cust_cnt, prev_cust),
            "is_currency": False,
            "available": cust_cnt is not None,
            "reason": None if cust_cnt is not None else "Map a Customer ID column to track unique buyers.",
            "explanation": "Unique customers who made at least one purchase in the selected window.",
            "sparkline": [],
        },
    ]

    # Detect optional Discount_Percent impact (zero fabrication!)
    disc_col = next((c for c in sf.df.columns if "discount" in str(c).lower() and ("pct" in str(c).lower() or "percent" in str(c).lower())), None)
    if disc_col and sf.concept_map.get("selling_price") and sf.concept_map.get("quantity") and rev is not None:
        from app.engine.ingestion import parse_numeric_series
        list_gross = (parse_numeric_series(df_f[sf.concept_map["selling_price"]]) * parse_numeric_series(df_f[sf.concept_map["quantity"]])).sum(min_count=1)
        disc_val = _f(float(list_gross) - rev) if pd.notna(list_gross) else None
        if disc_val is not None and disc_val > 0.01:
            overview_metrics.append({
                "key": "discounts_given",
                "label": "Discounts Given",
                "value": disc_val,
                "previous_value": None,
                "delta_pct": None,
                "sublabel": f"{disc_val / float(list_gross) * 100:.1f}% of gross" if float(list_gross) > 0 else None,
                "is_currency": True,
                "available": True,
                "reason": None,
                "explanation": "Difference between list price × quantity and discounted Line Total revenue.",
                "sparkline": [],
            })

    return {
        "has_data": True,
        "source": f"{sf.filename} · {sf.sheet_name}",
        "active_sheet_id": sf.sheet_id,
        "sales_sheet_options": sales_options,
        "total_rows_matched": total_filtered_rows,
        "active_filter_count": active_filter_count,
        "date_range": {"start": date_min, "end": date_max} if date_min else None,
        "last_updated": datetime.now(timezone.utc).isoformat(),
        "warnings": warnings,
        "overview_metrics": overview_metrics,
        "available_charts": available_charts,
        "trends": trends,
        "waterfall": waterfall,
        "category_treemap": category_treemap,
        "expense_treemap": expense_treemap,
        "pareto_products": pareto_products,
        "price_volume_scatter": price_volume_scatter,
        "weekday_heatmap": weekday_heatmap,
        "weekday_summary": weekday_summary,
        "variant_matrix": variant_matrix,
        "customer_snapshot": cust_snap,
        "inventory_snapshot": inv_snap,
        "production_trend": prod_snap,
    }
