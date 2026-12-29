from __future__ import annotations

from typing import Any, Dict, List

import numpy as np
import pandas as pd
from scipy.cluster.vq import kmeans2
from sqlalchemy.orm import Session

try:
    from sklearn.cluster import KMeans  # type: ignore
    from sklearn.preprocessing import StandardScaler  # type: ignore
    HAS_SKLEARN_CLUSTER = True
except Exception:
    HAS_SKLEARN_CLUSTER = False

from app.engine.analytics import get_primary_sales_frame, load_business_frames, normalize_sales_df
from app.engine.cache import business_data_version, get_or_compute


def _anonymize_id(raw_id: str, idx: int) -> str:
    s = str(raw_id).strip()
    if "@" in s:
        return f"Customer #{idx + 1}"
    if len(s) > 14 and " " in s:
        # Likely a full personal name; mask for privacy
        parts = s.split()
        return f"{parts[0][0]}. {parts[-1][0]}***"
    return s


def compute_customer_intelligence(db: Session, business_id: str) -> Dict[str, Any]:
    ver = business_data_version(db, business_id)
    return get_or_compute(
        ("customers", business_id, ver),
        lambda: _compute_customer_intelligence_uncached(db, business_id),
    )


def _compute_customer_intelligence_uncached(db: Session, business_id: str) -> Dict[str, Any]:
    frames = load_business_frames(db, business_id)
    sf = get_primary_sales_frame(frames)
    if not sf or "customer_id" not in sf.concept_map:
        return {
            "available": False,
            "reason": "No Customer ID column detected in your sales dataset.",
            "missing_data": ["Customer ID / Reference", "Date", "Revenue"],
            "segments": [],
            "customers": [],
        }

    sdf = normalize_sales_df(sf).dropna(subset=["_customer_id", "_revenue"])
    if sdf.empty:
        return {
            "available": False,
            "reason": "Sales dataset has no valid customer + revenue rows.",
            "segments": [],
            "customers": [],
        }

    has_dates = sdf["_date"].notna().any()
    ref_date = (sdf["_date"].max() + pd.Timedelta(days=1)) if has_dates else None

    if has_dates:
        agg = sdf.groupby("_customer_id", as_index=False).agg(
            last_date=("_date", "max"),
            first_date=("_date", "min"),
            frequency=("_revenue", "count"),
            monetary=("_revenue", "sum"),
            avg_spend=("_revenue", "mean"),
        )
        agg["recency_days"] = (ref_date - agg["last_date"]).dt.days.astype(int)
        # Observed lifespan in months (min 1)
        span_days = (agg["last_date"] - agg["first_date"]).dt.days.clip(lower=1)
        agg["clv_est"] = (agg["monetary"] * np.where(span_days >= 30, 365.0 / np.maximum(span_days, 90), 1.5)).round(2)
    else:
        agg = sdf.groupby("_customer_id", as_index=False).agg(
            frequency=("_revenue", "count"),
            monetary=("_revenue", "sum"),
            avg_spend=("_revenue", "mean"),
        )
        agg["recency_days"] = 0
        agg["clv_est"] = (agg["monetary"] * 1.2).round(2)

    total_customers = len(agg)
    repeat_customers = int((agg["frequency"] > 1).sum())
    repeat_rate = round(repeat_customers / max(total_customers, 1) * 100.0, 1)
    median_recency = float(agg["recency_days"].median()) if has_dates else 0.0
    inactive_threshold = max(30, int(round(median_recency * 1.8))) if has_dates else 999

    # K-Means segmentation when enough customers exist
    method = "RFM Rule-Based Scoring"
    if total_customers >= 12 and has_dates:
        features = agg[["recency_days", "frequency", "monetary"]].fillna(0.0).values.astype(float)
        stds = features.std(axis=0)
        stds[stds == 0] = 1.0
        scaled = (features - features.mean(axis=0)) / stds
        k = min(4, max(2, total_customers // 6))
        if HAS_SKLEARN_CLUSTER:
            method = "RFM + Scikit-learn K-Means Clustering"
            km = KMeans(n_clusters=k, n_init=10, random_state=42)
            agg["cluster"] = km.fit_predict(StandardScaler().fit_transform(features))
        else:
            method = "RFM + SciPy K-Means Clustering"
            np.random.seed(42)
            _, labels = kmeans2(scaled, k, minit="++", iter=25)
            agg["cluster"] = labels
        # Rank clusters by value score (high M + high F - high R)
        stats = agg.groupby("cluster")[["recency_days", "frequency", "monetary"]].mean()
        stats["score"] = (
            (stats["monetary"] - stats["monetary"].mean()) / (stats["monetary"].std() + 1e-6)
            + (stats["frequency"] - stats["frequency"].mean()) / (stats["frequency"].std() + 1e-6)
            - (stats["recency_days"] - stats["recency_days"].mean()) / (stats["recency_days"].std() + 1e-6)
        )
        ranked = stats["score"].sort_values(ascending=False).index.tolist()
        label_pool = ["Champions", "Loyal Customers", "Potential / Regular", "At-Risk / Inactive"]
        cluster_labels = {cid: label_pool[min(i, len(label_pool) - 1)] for i, cid in enumerate(ranked)}
        agg["segment"] = agg["cluster"].map(cluster_labels)
    else:
        q_mon = agg["monetary"].quantile(0.65)
        def _rule_seg(r):
            if r["frequency"] >= 3 and r["monetary"] >= q_mon:
                return "Champions"
            if has_dates and r["recency_days"] > inactive_threshold:
                return "At-Risk / Inactive"
            if r["frequency"] >= 2:
                return "Loyal Customers"
            return "Potential / Regular"
        agg["segment"] = agg.apply(_rule_seg, axis=1)

    agg["churn_risk"] = np.where(
        (has_dates) & (agg["recency_days"] > inactive_threshold),
        "high",
        np.where(
            (has_dates) & (agg["recency_days"] > max(14, inactive_threshold * 0.65)),
            "medium",
            "low",
        ),
    )

    seg_summary: List[Dict[str, Any]] = []
    total_rev = float(agg["monetary"].sum())
    action_map = {
        "Champions": "Reward with VIP perks, early access, or referral incentives to preserve retention.",
        "Loyal Customers": "Offer bundle upgrades and subscription/loyalty points to boost order value.",
        "Potential / Regular": "Send targeted second-purchase nudges based on top-selling categories.",
        "At-Risk / Inactive": "Launch a win-back offer or check-in survey; prioritize high historical spenders.",
    }
    for seg_name, grp in agg.groupby("segment"):
        seg_rev = float(grp["monetary"].sum())
        seg_summary.append({
            "segment": str(seg_name),
            "customers": int(len(grp)),
            "share_pct": round(len(grp) / max(total_customers, 1) * 100.0, 1),
            "revenue": round(seg_rev, 2),
            "revenue_share_pct": round(seg_rev / max(total_rev, 1) * 100.0, 1),
            "avg_recency_days": round(float(grp["recency_days"].mean()), 1) if has_dates else None,
            "avg_frequency": round(float(grp["frequency"].mean()), 1),
            "avg_spend": round(float(grp["avg_spend"].mean()), 2),
            "recommended_action": action_map.get(str(seg_name), "Monitor purchase cadence."),
        })
    seg_summary.sort(key=lambda s: s["revenue"], reverse=True)

    inactive_count = int((agg["churn_risk"] == "high").sum())
    top_customers = []
    agg_sorted = agg.sort_values("monetary", ascending=False).head(50)
    for idx, (_, r) in enumerate(agg_sorted.iterrows()):
        top_customers.append({
            "customer_ref": _anonymize_id(r["_customer_id"], idx),
            "segment": str(r["segment"]),
            "recency_days": int(r["recency_days"]) if has_dates else None,
            "frequency": int(r["frequency"]),
            "total_spend": round(float(r["monetary"]), 2),
            "avg_spend": round(float(r["avg_spend"]), 2),
            "estimated_clv": round(float(r["clv_est"]), 2),
            "churn_risk": str(r["churn_risk"]),
        })

    return {
        "available": True,
        "source": f"{sf.filename} · {sf.sheet_name}",
        "methodology": method,
        "privacy_note": "Customer identifiers that resemble personal names or emails are masked automatically.",
        "inactive_threshold_days": inactive_threshold if has_dates else None,
        "summary": {
            "total_customers": total_customers,
            "repeat_customers": repeat_customers,
            "repeat_rate_pct": repeat_rate,
            "inactive_at_risk": inactive_count,
            "avg_customer_spend": round(float(agg["monetary"].mean()), 2),
            "avg_estimated_clv": round(float(agg["clv_est"].mean()), 2),
            "total_revenue": round(total_rev, 2),
        },
        "segments": seg_summary,
        "customers": top_customers,
    }
