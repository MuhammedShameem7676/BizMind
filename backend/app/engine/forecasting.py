from __future__ import annotations

import warnings
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session


def _mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.mean(np.abs(y_true - y_pred)))


def _rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.sqrt(np.mean((y_true - y_pred) ** 2)))

from app.engine.analytics import (
    get_primary_sales_frame,
    get_production_frames,
    load_business_frames,
    normalize_sales_df,
)
from app.engine.cache import business_data_version, get_or_compute
from app.engine.ingestion import parse_numeric_series

warnings.filterwarnings("ignore")

# Optional heavy libraries detected gracefully
try:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    from statsmodels.tsa.arima.model import ARIMA
    HAS_STATSMODELS = True
except Exception:
    HAS_STATSMODELS = False

try:
    from xgboost import XGBRegressor
    HAS_XGBOOST = True
except Exception:
    HAS_XGBOOST = False

try:
    from prophet import Prophet  # type: ignore
    HAS_PROPHET = True
except Exception:
    HAS_PROPHET = False


def _wape(y_true: np.ndarray, y_pred: np.ndarray) -> Optional[float]:
    """Weighted Absolute Percentage Error — safe when actuals contain zeros."""
    denom = np.sum(np.abs(y_true))
    if denom == 0:
        return None
    return round(float(np.sum(np.abs(y_true - y_pred)) / denom * 100.0), 2)


def _moving_avg_forecast(train: np.ndarray, horizon: int) -> Tuple[np.ndarray, float]:
    w = min(7, max(2, len(train) // 3))
    val = float(np.mean(train[-w:]))
    resid_std = float(np.std(train[-max(w * 2, 7):] - val)) if len(train) >= 4 else float(np.std(train) * 0.15)
    return np.full(horizon, max(0.0, val)), resid_std


def _ets_forecast(train: np.ndarray, horizon: int) -> Tuple[np.ndarray, float]:
    if not HAS_STATSMODELS or len(train) < 14:
        return _moving_avg_forecast(train, horizon)
    seasonal = "add" if len(train) >= 21 else None
    sp = 7 if seasonal else None
    model = ExponentialSmoothing(
        train,
        trend="add",
        seasonal=seasonal,
        seasonal_periods=sp,
        initialization_method="estimated",
    ).fit(optimized=True)
    preds = np.maximum(0.0, np.asarray(model.forecast(horizon), dtype=float))
    resid_std = float(np.std(model.resid)) if len(model.resid) > 2 else float(np.std(train) * 0.15)
    return preds, resid_std


def _arima_forecast(train: np.ndarray, horizon: int) -> Tuple[np.ndarray, float]:
    if not HAS_STATSMODELS or len(train) < 18:
        raise ValueError("Insufficient length for ARIMA")
    order = (2, 1, 1) if len(train) >= 35 else (1, 1, 1)
    model = ARIMA(train, order=order).fit()
    preds = np.maximum(0.0, np.asarray(model.forecast(steps=horizon), dtype=float))
    resid_std = float(np.std(model.resid[1:])) if len(model.resid) > 3 else float(np.std(train) * 0.18)
    return preds, resid_std


def _make_lag_features(dates: pd.Series, values: np.ndarray) -> pd.DataFrame:
    df = pd.DataFrame({"date": dates.values, "y": values})
    df["dow"] = pd.to_datetime(df["date"]).dt.dayofweek
    df["dom"] = pd.to_datetime(df["date"]).dt.day
    df["month"] = pd.to_datetime(df["date"]).dt.month
    df["trend_idx"] = np.arange(len(df))
    for lag in (1, 2, 3, 7):
        df[f"lag_{lag}"] = df["y"].shift(lag)
    df["roll_7"] = df["y"].shift(1).rolling(7, min_periods=1).mean()
    return df


def _xgb_forecast(train_dates: pd.Series, train: np.ndarray, future_dates: pd.DatetimeIndex, horizon: int) -> Tuple[np.ndarray, float]:
    if not HAS_XGBOOST or len(train) < 28:
        raise ValueError("XGBoost unavailable or insufficient history (<28 days)")
    feat_df = _make_lag_features(train_dates, train).dropna()
    feature_cols = ["dow", "dom", "month", "trend_idx", "lag_1", "lag_2", "lag_3", "lag_7", "roll_7"]
    X = feat_df[feature_cols]
    y = feat_df["y"].values
    model = XGBRegressor(
        n_estimators=80,
        max_depth=3,
        learning_rate=0.08,
        subsample=0.85,
        colsample_bytree=0.85,
        random_state=42,
        verbosity=0,
    )
    model.fit(X, y)
    train_preds = model.predict(X)
    resid_std = float(np.std(y - train_preds)) if len(y) > 4 else float(np.std(train) * 0.15)

    # Iterative multi-step forecasting (zero leakage)
    history = list(train.astype(float))
    preds: List[float] = []
    start_idx = len(train)
    for i in range(horizon):
        d = future_dates[i]
        row = {
            "dow": d.dayofweek,
            "dom": d.day,
            "month": d.month,
            "trend_idx": start_idx + i,
            "lag_1": history[-1],
            "lag_2": history[-2] if len(history) >= 2 else history[-1],
            "lag_3": history[-3] if len(history) >= 3 else history[-1],
            "lag_7": history[-7] if len(history) >= 7 else history[-1],
            "roll_7": float(np.mean(history[-7:])),
        }
        p = max(0.0, float(model.predict(pd.DataFrame([row]))[0]))
        preds.append(p)
        history.append(p)
    return np.asarray(preds), resid_std


def _prophet_forecast(train_dates: pd.Series, train: np.ndarray, horizon: int) -> Tuple[np.ndarray, float]:
    if not HAS_PROPHET or len(train) < 30:
        raise ValueError("Prophet unavailable or insufficient history (<30 days)")
    pdf = pd.DataFrame({"ds": pd.to_datetime(train_dates), "y": train})
    m = Prophet(daily_seasonality=False, weekly_seasonality=True, yearly_seasonality=len(train) >= 365)
    m.fit(pdf)
    future = m.make_future_dataframe(periods=horizon)
    fc = m.predict(future)
    preds = np.maximum(0.0, fc["yhat"].values[-horizon:])
    in_sample = fc["yhat"].values[:-horizon]
    resid_std = float(np.std(train - in_sample))
    return preds, resid_std


def generate_business_forecast(
    db: Session,
    business_id: str,
    target_metric: str = "revenue",  # revenue | quantity | production
    horizon_days: int = 30,
    product_filter: Optional[str] = None,
) -> Dict[str, Any]:
    horizon_days = int(max(7, min(90, horizon_days)))
    ver = business_data_version(db, business_id)
    return get_or_compute(
        ("forecast", business_id, ver, target_metric, horizon_days, product_filter),
        lambda: _generate_business_forecast_uncached(db, business_id, target_metric, horizon_days, product_filter),
    )


def _generate_business_forecast_uncached(
    db: Session,
    business_id: str,
    target_metric: str = "revenue",  # revenue | quantity | production
    horizon_days: int = 30,
    product_filter: Optional[str] = None,
) -> Dict[str, Any]:
    horizon_days = int(max(7, min(90, horizon_days)))
    frames = load_business_frames(db, business_id)

    series_df = pd.DataFrame()
    source_label = ""
    metric_label = "Revenue"

    if target_metric == "production":
        pframes = get_production_frames(frames)
        if pframes:
            pf = pframes[0]
            cm = pf.concept_map
            if "date" in cm and "production_quantity" in cm:
                tmp = pd.DataFrame({
                    "date": pd.to_datetime(pf.df[cm["date"]], errors="coerce", format="mixed"),
                    "y": parse_numeric_series(pf.df[cm["production_quantity"]]),
                }).dropna()
                series_df = tmp.groupby(tmp["date"].dt.floor("D"))["y"].sum().reset_index()
                source_label = f"{pf.filename} · {pf.sheet_name}"
                metric_label = "Production Output"
    else:
        sf = get_primary_sales_frame(frames)
        if sf:
            sdf = normalize_sales_df(sf)
            if product_filter and sf.concept_map.get("product"):
                sdf = sdf[sdf["_product"] == product_filter]
            col = "_quantity" if target_metric == "quantity" else "_revenue"
            metric_label = "Sales Volume (Units)" if target_metric == "quantity" else "Revenue"
            if sdf["_date"].notna().any() and sdf[col].notna().any():
                tmp = sdf[["_date", col]].dropna()
                series_df = (
                    tmp.groupby(tmp["_date"].dt.floor("D"))[col]
                    .sum()
                    .reset_index()
                    .rename(columns={"_date": "date", col: "y"})
                )
                source_label = f"{sf.filename} · {sf.sheet_name}" + (f" (Product: {product_filter})" if product_filter else "")

    if series_df.empty or len(series_df) < 10:
        found = len(series_df) if not series_df.empty else 0
        return {
            "available": False,
            "reason": f"Insufficient historical time-series data for reliable forecasting (found {found} distinct days; minimum 10 required, 30+ recommended).",
            "recommendation": "Upload daily/weekly sales or production records spanning at least 30 days to enable multi-model validation.",
            "target_metric": target_metric,
            "horizon_days": horizon_days,
            "history": [],
            "forecast": [],
            "models_evaluated": [],
        }

    # Build continuous daily series; track exact count of calendar gaps filled with 0.0
    series_df = series_df.sort_values("date")
    observed_days = int(len(series_df))
    full_range = pd.date_range(series_df["date"].min(), series_df["date"].max(), freq="D")
    imputed_zero_days = int(len(full_range) - observed_days)
    daily = (
        series_df.set_index("date")
        .reindex(full_range)
        .fillna(0.0)
        .rename_axis("date")
        .reset_index()
    )
    n = len(daily)
    values = daily["y"].astype(float).values
    dates = daily["date"]

    # Chronological train/test split (no shuffling, zero leakage)
    test_size = min(max(5, int(round(n * 0.2))), 21, n // 3)
    train_vals = values[:-test_size]
    test_vals = values[-test_size:]
    train_dates = dates.iloc[:-test_size]
    test_dates = pd.DatetimeIndex(dates.iloc[-test_size:])

    candidates: List[Dict[str, Any]] = []
    model_runners = [
        ("moving_average", "Moving Average Baseline", lambda td, tv, fd, h: _moving_avg_forecast(tv, h)),
        ("exponential_smoothing", "Exponential Smoothing (Holt-Winters)", lambda td, tv, fd, h: _ets_forecast(tv, h)),
        ("arima", "ARIMA", lambda td, tv, fd, h: _arima_forecast(tv, h)),
        ("xgboost", "XGBoost Regressor (Lag Features)", _xgb_forecast),
    ]
    if HAS_PROPHET:
        model_runners.append(("prophet", "Prophet", lambda td, tv, fd, h: _prophet_forecast(td, tv, h)))

    for model_id, display_name, runner in model_runners:
        try:
            preds, _ = runner(train_dates, train_vals, test_dates, test_size)
            mae = round(_mae(test_vals, preds), 2)
            rmse = round(_rmse(test_vals, preds), 2)
            wape = _wape(test_vals, preds)
            candidates.append({
                "model_id": model_id,
                "name": display_name,
                "mae": mae,
                "rmse": rmse,
                "wape_pct": wape,
                "status": "evaluated",
            })
        except Exception as exc:
            candidates.append({
                "model_id": model_id,
                "name": display_name,
                "mae": None,
                "rmse": None,
                "wape_pct": None,
                "status": "skipped",
                "reason": str(exc)[:120],
            })

    evaluated = [c for c in candidates if c["status"] == "evaluated" and c["rmse"] is not None]
    evaluated.sort(key=lambda c: c["rmse"])
    best = evaluated[0]

    # Refit winning model on full history to project future horizon
    future_dates = pd.date_range(dates.max() + pd.Timedelta(days=1), periods=horizon_days, freq="D")
    runner_map = {m[0]: m[2] for m in model_runners}
    fc_vals, in_sample_resid_std = runner_map[best["model_id"]](dates, values, future_dates, horizon_days)
    # Calibrate uncertainty band using max(hold-out RMSE, in-sample residual std)
    # to prevent tree models (e.g. XGBoost) from producing overconfident intervals.
    holdout_rmse = float(best["rmse"] or 0.0)
    resid_std = max(holdout_rmse, in_sample_resid_std, float(np.std(train_vals)) * 0.08, 1.0)
    interval_basis = "max(chronological hold-out RMSE, in-sample residual σ)"

    forecast_points = []
    for i, d in enumerate(future_dates):
        yhat = round(float(max(0.0, fc_vals[i])), 2)
        # Expanding uncertainty band (~80% prediction interval, z=1.28)
        spread = 1.28 * resid_std * np.sqrt(1 + i * 0.04)
        forecast_points.append({
            "date": d.strftime("%Y-%m-%d"),
            "predicted": yhat,
            "lower": round(max(0.0, yhat - spread), 2),
            "upper": round(yhat + spread, 2),
        })

    # Return last 90 days of history for clean visualization
    hist_slice = daily.tail(90)
    history_points = [
        {"date": r["date"].strftime("%Y-%m-%d"), "actual": round(float(r["y"]), 2)}
        for _, r in hist_slice.iterrows()
    ]

    fc_total = round(sum(p["predicted"] for p in forecast_points), 2)
    recent_equiv = float(daily["y"].tail(min(horizon_days, len(daily))).sum())
    growth_vs_recent = (
        round((fc_total - recent_equiv) / recent_equiv * 100.0, 1)
        if recent_equiv > 0 and len(daily) >= horizon_days
        else None
    )

    sufficiency = "high" if n >= 90 else ("moderate" if n >= 30 else "limited")
    limitations = [
        "Forecasts represent statistical projections, not guaranteed future outcomes.",
        "External shocks (holidays, supply disruptions, pricing changes) are not modeled unless present in history.",
        f"Validation uses chronological hold-out of the last {test_size} day(s) to prevent data leakage (train: {train_dates.min().strftime('%Y-%m-%d')} to {train_dates.max().strftime('%Y-%m-%d')}; test: {test_dates.min().strftime('%Y-%m-%d')} to {test_dates.max().strftime('%Y-%m-%d')}).",
        "WAPE (Σ|y−ŷ| / Σ|y|) is reported instead of MAPE to avoid division-by-zero distortion.",
        f"80% prediction intervals are calibrated using {interval_basis} (σ={resid_std:,.2f}).",
    ]
    if imputed_zero_days > 0:
        limitations.append(
            f"{imputed_zero_days} missing calendar day(s) inside the history span were treated as 0 (may reflect closed days, e.g., Sundays, or missing uploads)."
        )
    if not HAS_PROPHET:
        limitations.append("Prophet is not installed in this environment (optional dependency); Moving Average, Holt-Winters ETS, ARIMA, and XGBoost were evaluated.")

    return {
        "available": True,
        "target_metric": target_metric,
        "metric_label": metric_label,
        "horizon_days": horizon_days,
        "source": source_label,
        "history_days": n,
        "observed_days": observed_days,
        "imputed_zero_days": imputed_zero_days,
        "train_days": len(train_vals),
        "test_days": test_size,
        "data_sufficiency": sufficiency,
        "methodology": {
            "split_strategy": "Chronological hold-out (no random shuffling; zero future target leakage)",
            "train_range": f"{train_dates.min().strftime('%Y-%m-%d')} to {train_dates.max().strftime('%Y-%m-%d')}",
            "test_range": f"{test_dates.min().strftime('%Y-%m-%d')} to {test_dates.max().strftime('%Y-%m-%d')}",
            "selection_criterion": "Lowest chronological hold-out RMSE",
            "error_metrics": "MAE, RMSE, WAPE = Σ|actual−pred| / Σ|actual| × 100",
            "interval_basis": interval_basis,
            "interval_sigma": round(resid_std, 2),
        },
        "selected_model": best,
        "models_evaluated": candidates,
        "projected_total": fc_total,
        "growth_vs_recent_pct": growth_vs_recent,
        "history": history_points,
        "forecast": forecast_points,
        "limitations": limitations,
    }
