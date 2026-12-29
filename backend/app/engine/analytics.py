from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.engine.cache import business_data_version, get_or_compute
from app.engine.ingestion import load_processed_df, parse_numeric_series
from app.models import Dataset, DatasetSheet


import threading
from collections import OrderedDict

_NORM_LOCK = threading.Lock()
_NORM_CACHE: "OrderedDict[Tuple, Tuple[pd.DataFrame, int]]" = OrderedDict()
_NORM_CACHE_MAX = 16


@dataclass
class CanonicalFrame:
    df: pd.DataFrame
    concept_map: Dict[str, str]
    sheet_id: str
    sheet_name: str
    filename: str
    category: str


def _safe_float(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float(v)
        if np.isnan(f) or np.isinf(f):
            return None
        return round(f, 2)
    except Exception:
        return None


def load_business_frames(db: Session, business_id: str) -> List[CanonicalFrame]:
    """Load all processed sheets for a business with their confirmed concept mappings."""
    datasets = (
        db.query(Dataset)
        .filter(Dataset.business_id == business_id)
        .order_by(Dataset.uploaded_at.asc())
        .all()
    )
    frames: List[CanonicalFrame] = []
    for ds in datasets:
        for sh in ds.sheets:
            df = load_processed_df(sh.processed_path)
            if df.empty:
                continue
            cmap: Dict[str, str] = {}
            for col in sh.columns:
                concept = col.confirmed_concept or col.suggested_concept
                if concept and concept != "other" and col.original_name in df.columns:
                    # Keep first strong mapping if duplicated
                    if concept not in cmap:
                        cmap[concept] = col.original_name
            frames.append(
                CanonicalFrame(
                    df=df,
                    concept_map=cmap,
                    sheet_id=sh.id,
                    sheet_name=sh.sheet_name,
                    filename=ds.original_filename,
                    category=sh.category,
                )
            )
    return frames


def _find_master_cost_map(frame: CanonicalFrame, all_frames: List[CanonicalFrame]) -> Tuple[Optional[str], Optional[Dict[str, float]], Optional[str]]:
    """
    If a sales sheet lacks a purchase_cost/COGS column, look for a sibling
    Product_Master / catalog sheet that DOES contain a cost column.
    Returns (sales_join_col, {key: unit_cost}, master_label) or (None, None, None).
    Never fabricates costs.
    """
    import re
    cost_pats = [r"(unit_?cost|purchase_?cost|cost_?price|buy_?price|cogs|unit_?cp|cp_?inr|wholesale_?price|^cost$|^cp$)"]
    id_pats = [r"^(product_?id|item_?id|sku|sku_?id|stock_?code|product_?code|prod_?id)$"]
    name_pats = [r"^(product_?name|item_?name|product|item|sku_?name|item_?title|dish_?name)$"]

    def _find_col(cols: List[str], pats: List[str]) -> Optional[str]:
        for pat in pats:
            for c in cols:
                if re.search(pat, str(c).strip().lower()):
                    return c
        return None

    scols = list(frame.df.columns)
    masters = sorted(
        [
            f for f in all_frames
            if f.sheet_id != frame.sheet_id
            and (
                bool(re.search(r"master|catalog|price_?list|sku_?list|item_?master|product_?master", f.sheet_name.lower()))
                or f.category not in ("sales", "orders", "expenses", "production")
            )
        ],
        key=lambda f: (1 if re.search(r"master|catalog|price_?list|product|item", f.sheet_name.lower()) else 0, len(f.df)),
        reverse=True,
    )
    for mf in masters:
        mcols = list(mf.df.columns)
        m_cost_col = mf.concept_map.get("purchase_cost") or _find_col(mcols, cost_pats)
        if not m_cost_col or m_cost_col not in mf.df.columns:
            continue
        # Never accidentally join a numeric-only column that isn't a cost column
        costs = parse_numeric_series(mf.df[m_cost_col])
        if not costs.notna().any():
            continue

        # Try joining by Product ID first, then by Product Name, requiring actual key overlap
        for pats in (id_pats, name_pats):
            s_key = _find_col(scols, pats)
            m_key = _find_col(mcols, pats)
            if s_key and m_key:
                pair = pd.DataFrame({
                    "_k": mf.df[m_key].astype(str).str.strip(),
                    "_c": costs,
                }).dropna()
                pair = pair[pair["_k"] != ""]
                if not pair.empty:
                    cost_map = {str(k): float(v) for k, v in pair.groupby("_k")["_c"].median().to_dict().items()}
                    sales_keys = set(frame.df[s_key].dropna().astype(str).str.strip().head(5000).tolist())
                    if sales_keys & set(cost_map.keys()):
                        return s_key, cost_map, f"{mf.sheet_name}.{m_cost_col}"
    return None, None, None


def _has_cost_column(frame: CanonicalFrame, all_frames: List[CanonicalFrame]) -> bool:
    if "purchase_cost" in frame.concept_map:
        return True
    s_key, cmap, _ = _find_master_cost_map(frame, all_frames)
    return bool(s_key and cmap)


def list_sales_candidate_sheets(frames: List[CanonicalFrame]) -> List[Dict[str, Any]]:
    """Return all revenue/sales-bearing sheets so users can switch primary dataset on the Dashboard."""
    candidates = [
        f for f in frames
        if ("revenue" in f.concept_map or ("selling_price" in f.concept_map and "quantity" in f.concept_map))
        and f.category not in ("expenses", "inventory")
    ]
    if not candidates:
        candidates = [f for f in frames if "revenue" in f.concept_map and f.category != "expenses"]
    # Avoid listing summary sheet above its detailed line-item sibling if both exist
    candidates.sort(
        key=lambda f: (
            1 if f.category in ("sales", "orders") else 0,
            1 if "date" in f.concept_map else 0,
            len(f.df),
        ),
        reverse=True,
    )
    return [
        {
            "sheet_id": f.sheet_id,
            "filename": f.filename,
            "sheet_name": f.sheet_name,
            "label": f"{f.filename} · {f.sheet_name}",
            "row_count": len(f.df),
            "has_cost": _has_cost_column(f, frames),
            "has_category": "product_category" in f.concept_map,
        }
        for f in candidates
    ]


def get_primary_sales_frame(frames: List[CanonicalFrame], sheet_id: Optional[str] = None) -> Optional[CanonicalFrame]:
    """Select the primary sales/orders/revenue-bearing frame without merging unrelated sheets."""
    candidates = [
        f for f in frames
        if ("revenue" in f.concept_map or ("selling_price" in f.concept_map and "quantity" in f.concept_map))
        and f.category not in ("expenses", "inventory")
    ]
    if not candidates:
        candidates = [f for f in frames if "revenue" in f.concept_map and f.category != "expenses"]
    if not candidates:
        return None
    if sheet_id:
        match = next((f for f in candidates if f.sheet_id == sheet_id), None)
        if match:
            return match
    # Prefer sales/orders category, then presence of date, then row count
    candidates.sort(
        key=lambda f: (
            1 if f.category in ("sales", "orders") else 0,
            1 if "date" in f.concept_map else 0,
            len(f.df),
        ),
        reverse=True,
    )
    return candidates[0]


def get_expense_frames(frames: List[CanonicalFrame]) -> List[CanonicalFrame]:
    return [
        f for f in frames
        if f.category == "expenses"
        or ("expense_amount" in f.concept_map and f.category not in ("inventory", "sales", "orders", "production"))
    ]


def get_inventory_frames(frames: List[CanonicalFrame]) -> List[CanonicalFrame]:
    return [
        f for f in frames
        if f.category == "inventory" or "stock_quantity" in f.concept_map or "reorder_level" in f.concept_map
    ]


def get_production_frames(frames: List[CanonicalFrame]) -> List[CanonicalFrame]:
    return [
        f for f in frames
        if f.category in ("production", "operations")
        or "production_quantity" in f.concept_map
        or "wastage" in f.concept_map
        or "working_hours" in f.concept_map
    ]


def _normalize_sales_cached(
    frame: CanonicalFrame,
    all_frames: Optional[List[CanonicalFrame]] = None,
) -> Tuple[pd.DataFrame, int]:
    """Vectorized sales normalization cached by (sheet_id, len, columns, concept_map, master_sig, df object id)."""
    master_sig = tuple(
        (f.sheet_id, tuple(sorted(f.concept_map.items())), len(f.df))
        for f in (all_frames or [])
        if f.sheet_id != frame.sheet_id
    )
    key = (
        frame.sheet_id,
        id(frame.df),
        len(frame.df),
        tuple(sorted(frame.concept_map.items())),
        master_sig if "purchase_cost" not in frame.concept_map else (),
    )
    with _NORM_LOCK:
        hit = _NORM_CACHE.get(key)
        if hit is not None:
            _NORM_CACHE.move_to_end(key)
            return hit

    df = frame.df.copy()
    cm = frame.concept_map
    dup_rows = int(df.duplicated().sum()) if len(df) > 0 else 0

    if "date" in cm:
        s_dt = df[cm["date"]]
        if pd.api.types.is_datetime64_any_dtype(s_dt):
            df["_date"] = s_dt
        else:
            parsed = pd.to_datetime(s_dt, errors="coerce")
            if parsed.isna().mean() > 0.25 and s_dt.notna().any():
                parsed = pd.to_datetime(s_dt, errors="coerce", format="mixed")
            df["_date"] = parsed
    else:
        df["_date"] = pd.NaT

    if "revenue" in cm:
        df["_revenue"] = parse_numeric_series(df[cm["revenue"]])
    elif "selling_price" in cm and "quantity" in cm:
        df["_revenue"] = parse_numeric_series(df[cm["selling_price"]]) * parse_numeric_series(df[cm["quantity"]])
    else:
        df["_revenue"] = np.nan

    if "quantity" in cm:
        df["_quantity"] = parse_numeric_series(df[cm["quantity"]])
    else:
        df["_quantity"] = np.nan

    if "purchase_cost" in cm:
        raw_cost = parse_numeric_series(df[cm["purchase_cost"]])
        cost_col_lower = cm["purchase_cost"].strip().lower()
        explicit_unit_cost = any(k in cost_col_lower for k in ("unit_cp", "unit_cost", "buy_price", "cost_price")) or cost_col_lower == "cp"
        has_qty = df["_quantity"].notna().any()
        valid_mask = df["_revenue"].notna() & raw_cost.notna() & (df["_quantity"].fillna(1) > 1)
        if explicit_unit_cost and has_qty:
            df["_cost"] = raw_cost * df["_quantity"]
            df["_cost_mode"] = "unit_times_qty"
        elif valid_mask.any():
            sample_idx = valid_mask[valid_mask].index[:2000]
            unit_ratio = (raw_cost.loc[sample_idx] * df["_quantity"].loc[sample_idx]) / df["_revenue"].loc[sample_idx].replace(0, np.nan)
            line_ratio = raw_cost.loc[sample_idx] / df["_revenue"].loc[sample_idx].replace(0, np.nan)
            u_med = float(unit_ratio.dropna().median()) if not unit_ratio.dropna().empty else 99
            l_med = float(line_ratio.dropna().median()) if not line_ratio.dropna().empty else 99
            if abs(u_med - 0.65) < abs(l_med - 0.65) and u_med <= 1.25:
                df["_cost"] = raw_cost * df["_quantity"]
                df["_cost_mode"] = "unit_times_qty"
            else:
                df["_cost"] = raw_cost
                df["_cost_mode"] = "line_total"
        else:
            df["_cost"] = raw_cost
            df["_cost_mode"] = "line_total_no_qty"
    else:
        # Optional cross-sheet join with Product_Master cost column (only if genuinely present!)
        s_key, m_cost_map, m_label = _find_master_cost_map(frame, all_frames or [])
        if s_key and m_cost_map:
            unit_cost = df[s_key].astype(str).str.strip().map(m_cost_map)
            if unit_cost.notna().any():
                if df["_quantity"].notna().any():
                    df["_cost"] = unit_cost * df["_quantity"]
                    df["_cost_mode"] = f"master_unit_times_qty ({m_label})"
                else:
                    df["_cost"] = unit_cost
                    df["_cost_mode"] = f"master_unit_no_qty ({m_label})"
            else:
                df["_cost"] = np.nan
                df["_cost_mode"] = "unavailable"
        else:
            df["_cost"] = np.nan
            df["_cost_mode"] = "unavailable"

    for concept in ("product", "product_category", "customer_id", "order_id", "transaction_id", "size", "color", "supplier", "employee_id", "wastage", "working_hours", "production_quantity"):
        if concept in cm:
            col_s = df[cm[concept]]
            if concept in ("wastage", "working_hours", "production_quantity"):
                df[f"_{concept}"] = parse_numeric_series(col_s)
            elif pd.api.types.is_string_dtype(col_s) or col_s.dtype == object:
                df[f"_{concept}"] = col_s.where(col_s.notna() & (col_s != ""), None)
            else:
                df[f"_{concept}"] = col_s.where(col_s.notna(), None)
        else:
            df[f"_{concept}"] = None

    with _NORM_LOCK:
        _NORM_CACHE[key] = (df, dup_rows)
        _NORM_CACHE.move_to_end(key)
        while len(_NORM_CACHE) > _NORM_CACHE_MAX:
            _NORM_CACHE.popitem(last=False)
    return df, dup_rows


def normalize_sales_df(frame: CanonicalFrame) -> pd.DataFrame:
    """Return cached normalized working dataframe (do not mutate in-place)."""
    df, _ = _normalize_sales_cached(frame)
    return df


def normalize_expense_df(frame: CanonicalFrame) -> pd.DataFrame:
    df = frame.df.copy()
    cm = frame.concept_map
    df["_date"] = pd.to_datetime(df[cm["date"]], errors="coerce", format="mixed") if "date" in cm else pd.NaT
    amt_col = cm.get("expense_amount") or cm.get("revenue")
    df["_expense_amount"] = parse_numeric_series(df[amt_col]) if amt_col else np.nan
    cat_col = cm.get("expense_category") or cm.get("product_category")
    df["_expense_category"] = df[cat_col].fillna("Uncategorized").astype(str) if cat_col else "Uncategorized"
    return df


def apply_date_filter(df: pd.DataFrame, start_date: Optional[str], end_date: Optional[str]) -> pd.DataFrame:
    if "_date" not in df.columns or (not start_date and not end_date):
        return df
    out = df
    if start_date:
        s = pd.to_datetime(start_date, errors="coerce")
        if pd.notna(s):
            out = out[out["_date"] >= s]
    if end_date:
        e = pd.to_datetime(end_date, errors="coerce")
        if pd.notna(e):
            # Inclusive end date
            out = out[out["_date"] <= e + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)]
    return out


def compute_dashboard_summary(
    db: Session,
    business_id: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    granularity: str = "daily",  # daily | weekly | monthly
) -> Dict[str, Any]:
    ver = business_data_version(db, business_id)
    cache_key = ("dashboard", business_id, ver, start_date, end_date, granularity)
    return get_or_compute(
        cache_key,
        lambda: _compute_dashboard_summary_uncached(db, business_id, start_date, end_date, granularity),
    )


def _compute_dashboard_summary_uncached(
    db: Session,
    business_id: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    granularity: str = "daily",  # daily | weekly | monthly
) -> Dict[str, Any]:
    frames = load_business_frames(db, business_id)
    if not frames:
        return {
            "has_data": False,
            "message": "No datasets uploaded yet. Upload a CSV or Excel file to unlock analytics.",
            "kpis": {},
            "trends": [],
            "category_performance": [],
            "top_products": [],
            "expense_breakdown": [],
            "variant_performance": [],
            "provenance": {"sources": [], "date_range": None},
        }

    sales_frame = get_primary_sales_frame(frames)
    expense_frames = get_expense_frames(frames)
    sources: List[Dict[str, str]] = []

    kpis: Dict[str, Any] = {}
    trends: List[Dict[str, Any]] = []
    category_perf: List[Dict[str, Any]] = []
    top_products: List[Dict[str, Any]] = []
    expense_breakdown: List[Dict[str, Any]] = []
    variant_perf: List[Dict[str, Any]] = []
    date_range_min: Optional[str] = None
    date_range_max: Optional[str] = None

    total_revenue: Optional[float] = None
    total_cogs: Optional[float] = None
    total_expenses: Optional[float] = None
    gross_profit: Optional[float] = None
    net_profit: Optional[float] = None
    data_quality_warnings: List[str] = []
    exp_date_min: Optional[str] = None
    exp_date_max: Optional[str] = None

    sdf_f = pd.DataFrame()
    if sales_frame:
        sources.append({
            "filename": sales_frame.filename,
            "sheet_name": sales_frame.sheet_name,
            "category": sales_frame.category,
            "rows": str(len(sales_frame.df)),
        })
        sdf, dup_rows = _normalize_sales_cached(sales_frame, frames)
        if dup_rows > 0:
            data_quality_warnings.append(
                f"{dup_rows} exact duplicate row(s) detected in '{sales_frame.sheet_name}'. Records are preserved without silent removal — verify before finalizing financials."
            )
        sdf_f = apply_date_filter(sdf, start_date, end_date)
        null_rev = int(sdf_f["_revenue"].isna().sum())
        if null_rev > 0:
            data_quality_warnings.append(
                f"{null_rev} row(s) have missing/non-numeric revenue and are excluded from sum (not treated as zero)."
            )
        neg_rev = int((sdf_f["_revenue"].dropna() < 0).sum())
        if neg_rev > 0:
            data_quality_warnings.append(
                f"{neg_rev} row(s) have negative revenue (likely refunds or credit notes)."
            )
        if "_cost_mode" in sdf_f.columns and len(sdf_f) > 0 and str(sdf_f["_cost_mode"].iloc[0]) == "line_total_no_qty":
            cost_hdr = sales_frame.concept_map.get("purchase_cost", "")
            if any(k in cost_hdr.lower() for k in ("unit", "cp")):
                data_quality_warnings.append(
                    f"Column '{cost_hdr}' looks like unit cost, but no Quantity column is mapped — Gross Profit may be overstated until Quantity is mapped."
                )

        valid_dates = sdf_f["_date"].dropna()
        if len(valid_dates) > 0:
            date_range_min = valid_dates.min().strftime("%Y-%m-%d")
            date_range_max = valid_dates.max().strftime("%Y-%m-%d")

        if sdf_f["_revenue"].notna().any():
            total_revenue = _safe_float(sdf_f["_revenue"].sum(min_count=1))
            kpis["revenue"] = {
                "value": total_revenue,
                "label": "Total Revenue",
                "available": True,
                "methodology": "Sum of valid Revenue records (NaNs excluded)",
                "source": f"{sales_frame.filename} · {sales_frame.sheet_name}",
            }
        if sdf_f["_cost"].notna().any():
            total_cogs = _safe_float(sdf_f["_cost"].sum())
            cost_mode = str(sdf_f["_cost_mode"].iloc[0]) if "_cost_mode" in sdf_f.columns and len(sdf_f) > 0 else "line_total"
            if total_revenue is not None and total_cogs is not None:
                gross_profit = round(total_revenue - total_cogs, 2)
                margin = round(gross_profit / total_revenue * 100.0, 2) if total_revenue > 0 else None
                kpis["gross_profit"] = {
                    "value": gross_profit,
                    "label": "Gross Profit",
                    "available": True,
                    "sublabel": f"{margin}% margin" if margin is not None else None,
                    "methodology": f"Revenue − COGS ({cost_mode})",
                    "source": f"{sales_frame.filename} · {sales_frame.sheet_name}",
                }
        else:
            kpis["gross_profit"] = {
                "value": None,
                "label": "Gross Profit",
                "available": False,
                "reason": (
                    f"No Purchase Cost / COGS column found in '{sales_frame.sheet_name}' or Product_Master. "
                    "Add a Unit_Cost_INR (or COGS) column to calculate Gross Profit accurately."
                ),
            }

        # Transactions count (prefer unique order_id/transaction_id, else row count)
        if sales_frame.concept_map.get("transaction_id"):
            txns = int(sdf_f["_transaction_id"].dropna().nunique())
        elif sales_frame.concept_map.get("order_id"):
            txns = int(sdf_f["_order_id"].dropna().nunique())
        else:
            txns = int(len(sdf_f))
        kpis["transactions"] = {
            "value": txns,
            "label": "Transactions",
            "available": True,
            "source": f"{sales_frame.filename} · {sales_frame.sheet_name}",
        }

        if total_revenue is not None and txns > 0:
            kpis["aov"] = {
                "value": round(total_revenue / txns, 2),
                "label": "Avg Order Value",
                "available": True,
                "methodology": "Total Revenue ÷ Transactions",
            }
        else:
            kpis["aov"] = {"value": None, "label": "Avg Order Value", "available": False, "reason": "Requires Revenue and Transactions."}

        if sales_frame.concept_map.get("customer_id"):
            cust_count = int(sdf_f["_customer_id"].dropna().nunique())
            kpis["customers"] = {
                "value": cust_count,
                "label": "Customers",
                "available": True,
                "source": f"{sales_frame.filename} · {sales_frame.sheet_name}",
            }
        else:
            kpis["customers"] = {"value": None, "label": "Customers", "available": False, "reason": "No Customer ID column mapped."}

        if sdf_f["_quantity"].notna().any():
            kpis["products_sold"] = {
                "value": _safe_float(sdf_f["_quantity"].sum()),
                "label": "Units Sold",
                "available": True,
                "source": f"{sales_frame.filename} · {sales_frame.sheet_name}",
            }
        else:
            kpis["products_sold"] = {"value": None, "label": "Units Sold", "available": False, "reason": "No Quantity column mapped."}

        # Trends by granularity (vectorized — fast even on 500k+ rows)
        if sdf_f["_date"].notna().any() and sdf_f["_revenue"].notna().any():
            tdf = sdf_f.loc[sdf_f["_date"].notna(), ["_date", "_revenue", "_cost", "_quantity"]].copy()
            if granularity == "weekly":
                tdf["_period"] = tdf["_date"].dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d")
            elif granularity == "monthly":
                tdf["_period"] = tdf["_date"].dt.strftime("%Y-%m")
            else:
                tdf["_period"] = tdf["_date"].dt.strftime("%Y-%m-%d")

            agg = tdf.groupby("_period", as_index=False).agg(
                revenue=("_revenue", "sum"),
                cost=("_cost", lambda s: s.sum(min_count=1)),
                quantity=("_quantity", lambda s: s.sum(min_count=1)),
                records=("_revenue", "count"),
            ).sort_values("_period")

            for _, r in agg.iterrows():
                rev = _safe_float(r["revenue"]) or 0.0
                c = _safe_float(r["cost"])
                gp = round(rev - c, 2) if c is not None else None
                trends.append({
                    "period": str(r["_period"]),
                    "revenue": rev,
                    "cogs": c,
                    "gross_profit": gp,
                    "quantity": _safe_float(r["quantity"]),
                    "records": int(r["records"]),
                })

        # Category performance
        if sales_frame.concept_map.get("product_category") and sdf_f["_revenue"].notna().any():
            cdf = sdf_f.copy()
            cdf["_cat"] = cdf["_product_category"].fillna("Uncategorized")
            cagg = cdf.groupby("_cat", as_index=False).agg(
                revenue=("_revenue", "sum"),
                cost=("_cost", lambda s: s.sum(min_count=1)),
                quantity=("_quantity", lambda s: s.sum(min_count=1)),
                records=("_revenue", "count"),
            ).sort_values("revenue", ascending=False).head(12)
            for _, r in cagg.iterrows():
                rev = _safe_float(r["revenue"]) or 0.0
                c = _safe_float(r["cost"])
                category_perf.append({
                    "category": str(r["_cat"]),
                    "revenue": rev,
                    "gross_profit": round(rev - c, 2) if c is not None else None,
                    "quantity": _safe_float(r["quantity"]),
                    "records": int(r["records"]),
                    "share_pct": round(rev / total_revenue * 100.0, 1) if total_revenue and total_revenue > 0 else 0.0,
                })

        # Top products
        if sales_frame.concept_map.get("product") and sdf_f["_revenue"].notna().any():
            pdf = sdf_f.copy()
            pdf["_prod"] = pdf["_product"].fillna("Unknown")
            pagg = pdf.groupby("_prod", as_index=False).agg(
                revenue=("_revenue", "sum"),
                cost=("_cost", lambda s: s.sum(min_count=1)),
                quantity=("_quantity", lambda s: s.sum(min_count=1)),
                records=("_revenue", "count"),
            ).sort_values("revenue", ascending=False).head(15)
            for _, r in pagg.iterrows():
                rev = _safe_float(r["revenue"]) or 0.0
                c = _safe_float(r["cost"])
                gp = round(rev - c, 2) if c is not None else None
                margin = round(gp / rev * 100.0, 1) if gp is not None and rev > 0 else None
                top_products.append({
                    "product": str(r["_prod"]),
                    "revenue": rev,
                    "gross_profit": gp,
                    "margin_pct": margin,
                    "quantity": _safe_float(r["quantity"]),
                    "records": int(r["records"]),
                })

        # Variant performance (textile/apparel size & color)
        if sales_frame.concept_map.get("size") or sales_frame.concept_map.get("color"):
            vdf = sdf_f.copy()
            if sales_frame.concept_map.get("size") and sales_frame.concept_map.get("color"):
                vdf["_variant"] = vdf["_size"].fillna("N/A") + " · " + vdf["_color"].fillna("N/A")
            elif sales_frame.concept_map.get("size"):
                vdf["_variant"] = "Size " + vdf["_size"].fillna("N/A")
            else:
                vdf["_variant"] = vdf["_color"].fillna("N/A")
            vagg = vdf.groupby("_variant", as_index=False).agg(
                revenue=("_revenue", "sum"),
                quantity=("_quantity", lambda s: s.sum(min_count=1)),
            ).sort_values("revenue", ascending=False).head(12)
            variant_perf = [
                {
                    "variant": str(r["_variant"]),
                    "revenue": _safe_float(r["revenue"]) or 0.0,
                    "quantity": _safe_float(r["quantity"]),
                }
                for _, r in vagg.iterrows()
            ]

    # Expenses aggregation
    exp_rows_list: List[pd.DataFrame] = []
    for ef in expense_frames:
        edf = normalize_expense_df(ef)
        edf_f = apply_date_filter(edf, start_date, end_date)
        exp_rows_list.append(edf_f)
        sources.append({
            "filename": ef.filename,
            "sheet_name": ef.sheet_name,
            "category": ef.category,
            "rows": str(len(ef.df)),
        })

    if exp_rows_list:
        all_exp = pd.concat(exp_rows_list, ignore_index=True)
        valid_exp_dt = all_exp["_date"].dropna()
        if len(valid_exp_dt) > 0:
            exp_date_min = valid_exp_dt.min().strftime("%Y-%m-%d")
            exp_date_max = valid_exp_dt.max().strftime("%Y-%m-%d")
            if date_range_min and date_range_max:
                # Flag if sales and expense date windows diverge meaningfully (>14 days)
                s_min = pd.to_datetime(date_range_min)
                s_max = pd.to_datetime(date_range_max)
                e_min = valid_exp_dt.min()
                e_max = valid_exp_dt.max()
                if abs((s_max - e_max).days) > 14 or abs((s_min - e_min).days) > 14:
                    data_quality_warnings.append(
                        f"Date-range mismatch: Sales covers {date_range_min} to {date_range_max}, while Expenses covers {exp_date_min} to {exp_date_max}. Net Profit reflects full recorded sums across those windows."
                    )
        null_exp = int(all_exp["_expense_amount"].isna().sum())
        if null_exp > 0:
            data_quality_warnings.append(f"{null_exp} expense row(s) have missing amounts and were excluded from sum.")
        if all_exp["_expense_amount"].notna().any():
            total_expenses = _safe_float(all_exp["_expense_amount"].sum(min_count=1))
            kpis["expenses"] = {
                "value": total_expenses,
                "label": "Operating Expenses",
                "available": True,
                "source": ", ".join(f"{ef.filename} · {ef.sheet_name}" for ef in expense_frames),
            }
            eagg = all_exp.groupby("_expense_category", as_index=False).agg(
                amount=("_expense_amount", "sum"),
                records=("_expense_amount", "count"),
            ).sort_values("amount", ascending=False)
            for _, r in eagg.iterrows():
                amt = _safe_float(r["amount"]) or 0.0
                expense_breakdown.append({
                    "category": str(r["_expense_category"]),
                    "amount": amt,
                    "records": int(r["records"]),
                    "share_pct": round(amt / total_expenses * 100.0, 1) if total_expenses and total_expenses > 0 else 0.0,
                })

            # Merge monthly/period expenses into trends when possible
            if all_exp["_date"].notna().any() and trends:
                ed = all_exp.loc[all_exp["_date"].notna(), ["_date", "_expense_amount"]].copy()
                if granularity == "weekly":
                    ed["_period"] = ed["_date"].dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d")
                elif granularity == "monthly":
                    ed["_period"] = ed["_date"].dt.strftime("%Y-%m")
                else:
                    ed["_period"] = ed["_date"].dt.strftime("%Y-%m-%d")
                ep_map = ed.groupby("_period")["_expense_amount"].sum().to_dict()
                for pt in trends:
                    e_amt = _safe_float(ep_map.get(pt["period"], 0.0)) or 0.0
                    pt["expenses"] = e_amt
                    if pt["gross_profit"] is not None:
                        pt["net_profit"] = round(pt["gross_profit"] - e_amt, 2)
    else:
        kpis["expenses"] = {
            "value": None,
            "label": "Operating Expenses",
            "available": False,
            "reason": "Upload an Expenses sheet to track operating costs and calculate Net Profit.",
        }

    # Net Profit (strictly Revenue - COGS - OpEx, or clearly marked if COGS missing)
    if total_revenue is not None and total_expenses is not None:
        base_profit = gross_profit if gross_profit is not None else total_revenue
        net_profit = round(base_profit - total_expenses, 2)
        margin = round(net_profit / total_revenue * 100.0, 2) if total_revenue > 0 else None
        kpis["net_profit"] = {
            "value": net_profit,
            "label": "Net Profit" if total_cogs is not None else "Operating Surplus (no COGS)",
            "available": True,
            "sublabel": f"{margin}% margin" if margin is not None else None,
            "methodology": "Gross Profit − OpEx" if total_cogs is not None else "Revenue − OpEx (COGS unavailable)",
        }
    else:
        kpis["net_profit"] = {
            "value": None,
            "label": "Net Profit",
            "available": False,
            "reason": "Requires Revenue and Operating Expenses (plus COGS for exact net profit).",
        }

    # Handle manufacturing/production-only businesses gracefully
    if not sales_frame:
        prod_frames = get_production_frames(frames)
        if prod_frames:
            pf = prod_frames[0]
            cm = pf.concept_map
            if "production_quantity" in cm:
                qty_s = parse_numeric_series(pf.df[cm["production_quantity"]])
                kpis["products_sold"] = {
                    "value": _safe_float(qty_s.sum()),
                    "label": "Total Production Output",
                    "available": True,
                    "source": f"{pf.filename} · {pf.sheet_name}",
                }
            if "purchase_cost" in cm:
                cost_s = parse_numeric_series(pf.df[cm["purchase_cost"]])
                kpis["expenses"] = {
                    "value": _safe_float(cost_s.sum()),
                    "label": "Production Cost",
                    "available": True,
                    "source": f"{pf.filename} · {pf.sheet_name}",
                }

    return {
        "has_data": True,
        "granularity": granularity,
        "kpis": kpis,
        "trends": trends,
        "category_performance": category_perf,
        "top_products": top_products,
        "expense_breakdown": expense_breakdown,
        "variant_performance": variant_perf,
        "data_quality_warnings": data_quality_warnings,
        "provenance": {
            "sources": sources,
            "date_range": {"start": date_range_min, "end": date_range_max} if date_range_min else None,
            "expense_date_range": {"start": exp_date_min, "end": exp_date_max} if exp_date_min else None,
            "applied_filter": {"start": start_date, "end": end_date},
        },
    }


def compare_two_periods(
    db: Session,
    business_id: str,
    period_a_start: str,
    period_a_end: str,
    period_b_start: str,
    period_b_end: str,
) -> Dict[str, Any]:
    a = compute_dashboard_summary(db, business_id, period_a_start, period_a_end, granularity="daily")
    b = compute_dashboard_summary(db, business_id, period_b_start, period_b_end, granularity="daily")

    metrics = []
    for key in ("revenue", "gross_profit", "expenses", "net_profit", "transactions", "aov", "products_sold"):
        va = (a["kpis"].get(key) or {}).get("value")
        vb = (b["kpis"].get(key) or {}).get("value")
        label = (a["kpis"].get(key) or b["kpis"].get(key) or {}).get("label", key)
        if va is None and vb is None:
            continue
        delta = round(vb - va, 2) if (va is not None and vb is not None) else None
        pct = round((vb - va) / abs(va) * 100.0, 1) if (va is not None and vb is not None and va != 0) else None
        metrics.append({
            "key": key,
            "label": label,
            "period_a": va,
            "period_b": vb,
            "delta": delta,
            "pct_change": pct,
        })

    return {
        "period_a": {"start": period_a_start, "end": period_a_end},
        "period_b": {"start": period_b_start, "end": period_b_end},
        "metrics": metrics,
        "provenance": a.get("provenance", {}),
    }


def drill_down_records(
    db: Session,
    business_id: str,
    filter_type: Optional[str] = None,  # category | product | date | expense_category
    filter_value: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    frames = load_business_frames(db, business_id)
    if filter_type == "expense_category":
        eframes = get_expense_frames(frames)
        if not eframes:
            return {"columns": [], "rows": [], "total_matched": 0, "source": None}
        ef = eframes[0]
        df = ef.df.copy()
        cat_col = ef.concept_map.get("expense_category") or ef.concept_map.get("product_category")
        if cat_col and filter_value:
            df = df[df[cat_col].astype(str) == filter_value]
        source = f"{ef.filename} · {ef.sheet_name}"
    else:
        sf = get_primary_sales_frame(frames)
        if not sf:
            return {"columns": [], "rows": [], "total_matched": 0, "source": None}
        df = sf.df.copy()
        if filter_type == "category" and filter_value and sf.concept_map.get("product_category"):
            c = sf.concept_map["product_category"]
            df = df[df[c].astype(str) == filter_value]
        elif filter_type == "product" and filter_value and sf.concept_map.get("product"):
            c = sf.concept_map["product"]
            df = df[df[c].astype(str) == filter_value]
        elif filter_type == "date" and filter_value and sf.concept_map.get("date"):
            c = sf.concept_map["date"]
            dt = pd.to_datetime(df[c], errors="coerce", format="mixed")
            df = df[dt.dt.strftime("%Y-%m-%d").str.startswith(filter_value, na=False)]
        source = f"{sf.filename} · {sf.sheet_name}"

    total = len(df)
    preview = df.head(min(limit, 200)).copy()
    preview = preview.where(pd.notna(preview), None)
    rows = preview.to_dict(orient="records")
    # Make JSON-safe
    clean_rows = []
    for r in rows:
        cr = {}
        for k, v in r.items():
            if isinstance(v, (np.integer,)):
                cr[str(k)] = int(v)
            elif isinstance(v, (np.floating,)):
                cr[str(k)] = None if np.isnan(v) else round(float(v), 4)
            elif isinstance(v, (pd.Timestamp,)):
                cr[str(k)] = v.isoformat()
            else:
                cr[str(k)] = v
        clean_rows.append(cr)

    return {
        "source": source,
        "filter_type": filter_type,
        "filter_value": filter_value,
        "total_matched": total,
        "columns": [str(c) for c in df.columns],
        "rows": clean_rows,
    }
