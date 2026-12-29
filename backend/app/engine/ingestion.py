from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from app.config import get_settings
from app.engine.semantic import (
    classify_sheet_category,
    infer_dtype,
    normalize_col_name,
    suggest_column_concept,
)


def _clean_json_val(v: Any) -> Any:
    if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
        return None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return round(float(v), 4)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, (pd.Timestamp,)):
        return v.isoformat()
    return str(v) if not isinstance(v, (str, int, float, bool)) else v


def compute_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def save_raw_immutable(content: bytes, original_filename: str, business_id: str) -> Tuple[str, str]:
    settings = get_settings()
    ext = Path(original_filename).suffix.lower()
    raw_dir = settings.storage_path / "raw" / business_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    file_id = str(uuid.uuid4())
    dest = raw_dir / f"{file_id}{ext}"
    dest.write_bytes(content)
    return str(dest), compute_sha256(content)


def read_uploaded_sheets(file_path: str, file_type: str) -> Dict[str, pd.DataFrame]:
    """Read CSV, XLSX, or XLS into a dict of {sheet_name: DataFrame}."""
    path = Path(file_path)
    ft = file_type.lower().lstrip(".")
    if ft == "csv":
        # Try utf-8, fall back to latin-1
        try:
            df = pd.read_csv(path, low_memory=False)
        except UnicodeDecodeError:
            df = pd.read_csv(path, encoding="latin-1", low_memory=False)
        return {path.stem[:60] or "Sheet1": df}
    elif ft in ("xlsx", "xlsm"):
        xl = pd.ExcelFile(path, engine="openpyxl")
        sheets: Dict[str, pd.DataFrame] = {}
        for name in xl.sheet_names:
            df = xl.parse(name)
            if not df.empty or len(df.columns) > 0:
                sheets[str(name)] = df
        return sheets
    elif ft == "xls":
        xl = pd.ExcelFile(path, engine="xlrd")
        sheets = {}
        for name in xl.sheet_names:
            df = xl.parse(name)
            if not df.empty or len(df.columns) > 0:
                sheets[str(name)] = df
        return sheets
    else:
        raise ValueError(f"Unsupported file format: .{ft}. Please upload CSV, XLSX, or XLS.")


def save_processed_copy(df: pd.DataFrame, business_id: str, sheet_id: str) -> str:
    settings = get_settings()
    proc_dir = settings.storage_path / "processed" / business_id
    proc_dir.mkdir(parents=True, exist_ok=True)
    out_path = proc_dir / f"{sheet_id}.csv"
    df.to_csv(out_path, index=False)
    return str(out_path)


from collections import OrderedDict
import threading

_DF_CACHE_LOCK = threading.Lock()
_DF_CACHE: "OrderedDict[Tuple[str, int, int], pd.DataFrame]" = OrderedDict()
_DF_CACHE_MAX = 16


def load_processed_df(processed_path: str | None) -> pd.DataFrame:
    if not processed_path:
        return pd.DataFrame()
    p = Path(processed_path)
    if not p.exists():
        return pd.DataFrame()
    st = p.stat()
    key = (str(p.resolve()), st.st_mtime_ns, st.st_size)
    with _DF_CACHE_LOCK:
        cached = _DF_CACHE.get(key)
        if cached is not None:
            _DF_CACHE.move_to_end(key)
            return cached
    df = pd.read_csv(p, low_memory=False)
    with _DF_CACHE_LOCK:
        _DF_CACHE[key] = df
        _DF_CACHE.move_to_end(key)
        while len(_DF_CACHE) > _DF_CACHE_MAX:
            _DF_CACHE.popitem(last=False)
    return df


def parse_numeric_series(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    cleaned = (
        series.astype(str)
        .str.strip()
        .str.replace(r"[$€£₹,\s]", "", regex=True)
        .str.replace(r"%$", "", regex=True)
    )
    return pd.to_numeric(cleaned, errors="coerce")


def profile_dataframe(
    df: pd.DataFrame,
    sheet_name: str,
    memory: Dict[str, Tuple[str, str | None]] | None = None,
) -> Dict[str, Any]:
    """Comprehensive profiling of a single sheet without silently altering or discarding records."""
    # Clean completely empty header rows if any while keeping all actual data rows
    df_copy = df.copy()
    df_copy.columns = [str(c).strip() if str(c).strip() else f"Unnamed_{i+1}" for i, c in enumerate(df_copy.columns)]

    row_count = int(len(df_copy))
    col_count = int(len(df_copy.columns))
    duplicate_count = int(df_copy.duplicated().sum()) if row_count > 0 else 0
    missing_cell_count = int(df_copy.isna().sum().sum()) if row_count > 0 else 0

    total_cells = max(row_count * col_count, 1)
    completeness = 1.0 - (missing_cell_count / total_cells)
    dup_penalty = min(0.25, (duplicate_count / max(row_count, 1)) * 0.5)
    quality_score = round(float(np.clip((completeness - dup_penalty) * 100.0, 0.0, 100.0)), 1)

    columns_meta: List[Dict[str, Any]] = []
    date_start: str | None = None
    date_end: str | None = None
    concepts_for_class: List[str] = []

    for col in df_copy.columns:
        s = df_copy[col]
        dtype_str = infer_dtype(s)
        missing = int(s.isna().sum())
        missing_pct = round(missing / max(row_count, 1) * 100.0, 1)
        unique = int(s.nunique(dropna=True))
        is_id = bool(row_count >= 5 and unique / max(row_count - missing, 1) >= 0.85 and dtype_str in ("string", "integer", "object"))

        # Sample values (distinct, human-readable, max 5)
        non_null = s.dropna()
        samples = [_clean_json_val(v) for v in non_null.drop_duplicates().head(5).tolist()]

        # Numerical / date stats
        stats: Dict[str, Any] = {}
        if dtype_str in ("integer", "float", "numeric_string"):
            num = parse_numeric_series(s).dropna()
            if len(num) > 0:
                stats = {
                    "min": _clean_json_val(num.min()),
                    "max": _clean_json_val(num.max()),
                    "mean": _clean_json_val(num.mean()),
                    "median": _clean_json_val(num.median()),
                    "std": _clean_json_val(num.std()) if len(num) > 1 else 0.0,
                    "zeros": int((num == 0).sum()),
                    "negatives": int((num < 0).sum()),
                }
        elif dtype_str in ("datetime", "datetime_string"):
            dt = pd.to_datetime(s, errors="coerce", format="mixed").dropna()
            if len(dt) > 0:
                dmin = dt.min().strftime("%Y-%m-%d")
                dmax = dt.max().strftime("%Y-%m-%d")
                stats = {"min_date": dmin, "max_date": dmax, "distinct_dates": int(dt.dt.date.nunique())}
                if date_start is None or dmin < date_start:
                    date_start = dmin
                if date_end is None or dmax > date_end:
                    date_end = dmax
        else:
            top = non_null.astype(str).value_counts().head(5).to_dict()
            stats = {"top_values": {str(k)[:40]: int(v) for k, v in top.items()}}

        suggestion = suggest_column_concept(col, s, dtype_str, sheet_name=sheet_name, memory=memory)
        concepts_for_class.append(suggestion["concept"])

        columns_meta.append({
            "original_name": col,
            "detected_dtype": dtype_str,
            "suggested_concept": suggestion["concept"],
            "confirmed_concept": suggestion["concept"],
            "custom_label": suggestion.get("custom_label"),
            "confidence": suggestion["confidence"],
            "reasoning": suggestion["reasoning"],
            "sample_values": samples,
            "missing_count": missing,
            "missing_pct": missing_pct,
            "unique_count": unique,
            "is_identifier": is_id,
            "stats_json": stats,
        })

    category, cat_conf = classify_sheet_category(sheet_name, concepts_for_class)

    preview_rows = [
        {str(k): _clean_json_val(v) for k, v in row.items()}
        for row in df_copy.head(8).to_dict(orient="records")
    ]

    return {
        "df_clean_headers": df_copy,
        "sheet_name": sheet_name,
        "category": category,
        "category_confidence": cat_conf,
        "row_count": row_count,
        "column_count": col_count,
        "duplicate_count": duplicate_count,
        "missing_cell_count": missing_cell_count,
        "date_range_start": date_start,
        "date_range_end": date_end,
        "data_quality_score": quality_score,
        "columns": columns_meta,
        "profile_json": {
            "completeness_pct": round(completeness * 100.0, 1),
            "preview_rows": preview_rows,
            "detected_identifiers": [c["original_name"] for c in columns_meta if c["is_identifier"]],
            "numeric_columns": [c["original_name"] for c in columns_meta if c["detected_dtype"] in ("integer", "float", "numeric_string")],
            "date_columns": [c["original_name"] for c in columns_meta if c["detected_dtype"] in ("datetime", "datetime_string")],
            "normalized_headers": [normalize_col_name(c["original_name"]) for c in columns_meta],
        },
    }
