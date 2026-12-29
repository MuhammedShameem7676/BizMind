from __future__ import annotations

from typing import Any, Dict, List

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

try:
    from sklearn.ensemble import IsolationForest  # type: ignore
    HAS_SKLEARN_ISO = True
except Exception:
    HAS_SKLEARN_ISO = False

from app.engine.analytics import (
    get_expense_frames,
    get_primary_sales_frame,
    load_business_frames,
    normalize_expense_df,
    normalize_sales_df,
)
from app.engine.cache import business_data_version, get_or_compute


def detect_business_anomalies(db: Session, business_id: str) -> Dict[str, Any]:
    ver = business_data_version(db, business_id)
    return get_or_compute(
        ("anomalies", business_id, ver),
        lambda: _detect_business_anomalies_uncached(db, business_id),
    )


def _detect_business_anomalies_uncached(db: Session, business_id: str) -> Dict[str, Any]:
    """
    Detect statistical & ML anomalies (never labels anomalies as fraud without evidence).
    Combines Isolation Forest, Z-score, and rolling-average deviation.
    """
    frames = load_business_frames(db, business_id)
    anomalies: List[Dict[str, Any]] = []
    sources_checked: List[str] = []

    sf = get_primary_sales_frame(frames)
    if sf:
        sources_checked.append(f"{sf.filename} · {sf.sheet_name}")
        sdf = normalize_sales_df(sf)

        # 1. Daily revenue anomalies (Z-score + Isolation Forest)
        if sdf["_date"].notna().any() and sdf["_revenue"].notna().any():
            daily = (
                sdf.dropna(subset=["_date", "_revenue"])
                .groupby(sdf["_date"].dt.floor("D"))["_revenue"]
                .sum()
                .reset_index()
                .rename(columns={"_date": "date", "_revenue": "value"})
                .sort_values("date")
            )
            if len(daily) >= 10:
                vals = daily["value"].values.reshape(-1, 1)
                mean_v = float(np.mean(vals))
                std_v = float(np.std(vals))
                med_v = float(np.median(vals))
                mad_v = float(np.median(np.abs(vals - med_v))) or (std_v * 0.6745) or 1.0
                if HAS_SKLEARN_ISO:
                    iso = IsolationForest(contamination=min(0.08, 3 / len(daily)), random_state=42)
                    iso_pred = iso.fit_predict(vals)
                    anom_method = "Isolation Forest + Z-Score"
                else:
                    # Robust Modified Z-Score (Iglewicz-Hoaglin) fallback via NumPy/SciPy
                    mod_z = 0.6745 * (vals.flatten() - med_v) / mad_v
                    iso_pred = np.where(np.abs(mod_z) >= 2.8, -1, 1)
                    anom_method = "Modified Z-Score (MAD) + Rolling Baseline"
                daily["roll_med"] = daily["value"].rolling(7, center=True, min_periods=3).median().fillna(mean_v)

                for idx, row in daily.iterrows():
                    v = float(row["value"])
                    base = float(row["roll_med"])
                    z = (v - mean_v) / std_v if std_v > 0 else 0.0
                    is_iso = iso_pred[daily.index.get_loc(idx)] == -1
                    if is_iso or abs(z) >= 2.4:
                        low_b = round(max(0.0, mean_v - 2.0 * std_v), 2)
                        high_b = round(mean_v + 2.0 * std_v, 2)
                        dev_pct = round((v - mean_v) / mean_v * 100.0, 1) if mean_v > 0 else 0.0
                        kind = "revenue_spike" if v > mean_v else "revenue_drop"
                        anomalies.append({
                            "id": f"rev-day-{row['date'].strftime('%Y%m%d')}",
                            "date": row["date"].strftime("%Y-%m-%d"),
                            "metric": "Daily Revenue",
                            "type": kind,
                            "severity": "high" if abs(z) >= 3.0 else "medium",
                            "observed_value": round(v, 2),
                            "baseline_value": round(base, 2),
                            "expected_range": f"{low_b:,.0f} – {high_b:,.0f}",
                            "deviation_pct": dev_pct,
                            "z_score": round(z, 2),
                            "method": anom_method,
                            "possible_explanation": (
                                "Unusually high daily revenue — could reflect a bulk order, promotion, or holiday rush."
                                if v > mean_v
                                else "Unexpected revenue drop — check store hours, stockouts, weather, or data entry gaps."
                            ),
                            "suggested_investigation": "Review transactions on this date using the drill-down view and verify operational logs.",
                            "source": f"{sf.filename} · {sf.sheet_name}",
                        })

        # 2. Unusual individual transaction values
        if sdf["_revenue"].notna().any() and len(sdf) >= 20:
            rev_s = sdf["_revenue"].dropna()
            q1, q3 = float(rev_s.quantile(0.25)), float(rev_s.quantile(0.75))
            iqr = q3 - q1
            upper_fence = q3 + 3.0 * iqr if iqr > 0 else float(rev_s.mean() + 3.5 * rev_s.std())
            outliers = sdf[sdf["_revenue"] > upper_fence].sort_values("_revenue", ascending=False).head(6)
            for idx, r in outliers.iterrows():
                dt_str = r["_date"].strftime("%Y-%m-%d") if pd.notna(r["_date"]) else "N/A"
                prod = r["_product"] or "Record"
                obs = round(float(r["_revenue"]), 2)
                anomalies.append({
                    "id": f"txn-{idx}",
                    "date": dt_str,
                    "metric": f"Transaction Value ({prod})",
                    "type": "unusual_transaction",
                    "severity": "medium",
                    "observed_value": obs,
                    "baseline_value": round(float(rev_s.median()), 2),
                    "expected_range": f"{q1:,.0f} – {upper_fence:,.0f}",
                    "deviation_pct": round((obs - float(rev_s.median())) / max(float(rev_s.median()), 1) * 100.0, 1),
                    "z_score": round((obs - float(rev_s.mean())) / max(float(rev_s.std()), 1), 2),
                    "method": "IQR Extreme Fence (3×IQR)",
                    "possible_explanation": "Transaction significantly exceeds typical order value (could be a B2B/bulk order or misplaced decimal).",
                    "suggested_investigation": "Verify quantity, unit price, and invoice receipt. Statistical outlier ≠ fraud.",
                    "source": f"{sf.filename} · {sf.sheet_name}",
                })

    # 3. Expense spikes
    for ef in get_expense_frames(frames):
        sources_checked.append(f"{ef.filename} · {ef.sheet_name}")
        edf = normalize_expense_df(ef)
        if edf["_expense_amount"].notna().any() and len(edf) >= 6:
            for cat, grp in edf.groupby("_expense_category"):
                if len(grp) < 4:
                    continue
                vals = grp["_expense_amount"].dropna()
                med = float(vals.median())
                std = float(vals.std()) if len(vals) > 1 else 0.0
                if std <= 0 or med <= 0:
                    continue
                spikes = grp[grp["_expense_amount"] > med + 2.2 * std].sort_values("_expense_amount", ascending=False).head(3)
                for idx, r in spikes.iterrows():
                    dt_str = r["_date"].strftime("%Y-%m-%d") if pd.notna(r["_date"]) else "N/A"
                    obs = round(float(r["_expense_amount"]), 2)
                    anomalies.append({
                        "id": f"exp-{ef.sheet_id[:6]}-{idx}",
                        "date": dt_str,
                        "metric": f"Expense Spike ({cat})",
                        "type": "expense_spike",
                        "severity": "high" if obs > med * 1.8 else "medium",
                        "observed_value": obs,
                        "baseline_value": round(med, 2),
                        "expected_range": f"{max(0, med - std):,.0f} – {med + 2*std:,.0f}",
                        "deviation_pct": round((obs - med) / med * 100.0, 1),
                        "z_score": round((obs - float(vals.mean())) / std, 2),
                        "method": "Category Baseline Z-Score",
                        "possible_explanation": f"Expense entry in '{cat}' is well above the typical baseline of {med:,.2f}.",
                        "suggested_investigation": "Check vendor invoice for one-off repairs, annual prepayments, or duplicate billing.",
                        "source": f"{ef.filename} · {ef.sheet_name}",
                    })

    anomalies.sort(key=lambda a: (0 if a["severity"] == "high" else 1, abs(a.get("deviation_pct") or 0)), reverse=False)
    anomalies.sort(key=lambda a: (0 if a["severity"] == "high" else 1, -abs(a.get("z_score") or 0)))

    return {
        "available": bool(sources_checked),
        "sources_checked": sources_checked,
        "total_anomalies": len(anomalies),
        "high_severity_count": sum(1 for a in anomalies if a["severity"] == "high"),
        "note": "Statistical anomalies highlight unusual patterns for human review — they are not evidence of fraud.",
        "anomalies": anomalies[:40],
    }
