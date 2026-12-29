from __future__ import annotations

import re
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from app.engine.ingestion import infer_dtype, parse_numeric_series


ID_CONCEPTS = {"customer_id", "order_id", "transaction_id", "employee_id"}


def clean_sheet_dataframe(
    df: pd.DataFrame,
    concept_map: Dict[str, str],
    remove_duplicates: bool = False,
    drop_missing_dates: bool = False,
    drop_missing_revenue: bool = False,
    trim_whitespace: bool = False,
    normalize_text_case: str = "none",  # none | title | lower | upper
    numeric_fill_strategy: str = "none",  # none | median | mean | zero
) -> Dict[str, Any]:
    """
    Apply explicit, user-selected cleaning operations to a COPY of the processed
    dataframe. Never modifies the raw file and never silently applies rules the
    user did not opt into.
    """
    out = df.copy()
    rows_before = int(len(out))
    missing_before = int(out.isna().sum().sum())
    dup_before = int(out.duplicated().sum())

    actions_taken: List[str] = []
    cells_trimmed = 0
    duplicates_removed = 0
    missing_dates_dropped = 0
    missing_revenue_dropped = 0
    numeric_cells_filled = 0

    # 1. Trim whitespace & collapse multiple internal spaces on text columns
    if trim_whitespace:
        for col in out.columns:
            if out[col].dtype == object or pd.api.types.is_string_dtype(out[col]):
                orig = out[col].copy()
                mask = orig.notna()
                cleaned_s = orig[mask].astype(str).apply(lambda s: re.sub(r"\s+", " ", s.strip()))
                changed = int((orig[mask].astype(str) != cleaned_s).sum())
                if changed > 0:
                    out.loc[mask, col] = cleaned_s
                    cells_trimmed += changed
                # Turn empty strings after trim into real NaN
                empty_mask = out[col].notna() & (out[col].astype(str) == "")
                if empty_mask.any():
                    out.loc[empty_mask, col] = np.nan
                    cells_trimmed += int(empty_mask.sum())
        actions_taken.append(f"Trimmed whitespace / collapsed spaces in {cells_trimmed} cell(s).")

    # 2. Optional text case normalization (skip identifier columns to avoid breaking IDs/joins)
    if normalize_text_case in ("title", "lower", "upper"):
        skip_cols = {col for concept, col in concept_map.items() if concept in ID_CONCEPTS}
        target_concepts = {"product", "product_category", "expense_category", "supplier", "size", "color"}
        target_cols = [col for concept, col in concept_map.items() if concept in target_concepts and col in out.columns and col not in skip_cols]
        # If no catalog concepts mapped, normalize non-ID string columns safely
        if not target_cols:
            target_cols = [c for c in out.columns if c not in skip_cols and infer_dtype(out[c]) == "string"]
        case_changed = 0
        for col in target_cols:
            mask = out[col].notna()
            if not mask.any():
                continue
            orig_vals = out.loc[mask, col].astype(str)
            if normalize_text_case == "title":
                new_vals = orig_vals.str.title()
            elif normalize_text_case == "lower":
                new_vals = orig_vals.str.lower()
            else:
                new_vals = orig_vals.str.upper()
            diff = int((orig_vals != new_vals).sum())
            if diff > 0:
                out.loc[mask, col] = new_vals
                case_changed += diff
        actions_taken.append(f"Normalized text casing to '{normalize_text_case}' across {case_changed} cell(s).")

    # 3. Remove exact duplicate rows (run AFTER trimming so near-dups caused by spaces match cleanly)
    if remove_duplicates:
        before = len(out)
        out = out.drop_duplicates(keep="first").reset_index(drop=True)
        duplicates_removed = int(before - len(out))
        actions_taken.append(f"Removed {duplicates_removed} exact duplicate row(s).")

    # 4. Drop rows with missing/unparseable Date (only when explicitly requested)
    if drop_missing_dates:
        date_col = concept_map.get("date")
        if date_col and date_col in out.columns:
            parsed_dt = pd.to_datetime(out[date_col], errors="coerce", format="mixed")
            before = len(out)
            out = out[parsed_dt.notna()].reset_index(drop=True)
            missing_dates_dropped = int(before - len(out))
            actions_taken.append(f"Dropped {missing_dates_dropped} row(s) with missing/invalid '{date_col}'.")
        else:
            actions_taken.append("Skipped drop missing dates (no Date column mapped).")

    # 5. Drop rows with missing/non-numeric Revenue (only when explicitly requested)
    if drop_missing_revenue:
        rev_col = concept_map.get("revenue")
        if rev_col and rev_col in out.columns:
            parsed_rev = parse_numeric_series(out[rev_col])
            before = len(out)
            out = out[parsed_rev.notna()].reset_index(drop=True)
            missing_revenue_dropped = int(before - len(out))
            actions_taken.append(f"Dropped {missing_revenue_dropped} row(s) with missing/non-numeric '{rev_col}'.")
        else:
            actions_taken.append("Skipped drop missing revenue (no Revenue column mapped).")

    # 6. Explicit numeric blank filling (never automatic!)
    if numeric_fill_strategy in ("median", "mean", "zero"):
        skip_cols = {col for concept, col in concept_map.items() if concept in ID_CONCEPTS or concept == "date"}
        filled_cols: List[str] = []
        for col in out.columns:
            if col in skip_cols:
                continue
            dtype_str = infer_dtype(out[col])
            if dtype_str not in ("integer", "float", "numeric_string"):
                continue
            null_count = int(out[col].isna().sum())
            if null_count == 0:
                continue
            parsed_num = parse_numeric_series(out[col])
            if numeric_fill_strategy == "zero":
                fill_val = 0.0
            elif numeric_fill_strategy == "median":
                fill_val = float(parsed_num.median()) if parsed_num.notna().any() else None
            else:
                fill_val = float(parsed_num.mean()) if parsed_num.notna().any() else None
            if fill_val is None or np.isnan(fill_val):
                continue
            out[col] = parsed_num.fillna(round(fill_val, 4))
            numeric_cells_filled += null_count
            filled_cols.append(f"{col} ({null_count} → {round(fill_val, 2)})")
        if filled_cols:
            actions_taken.append(f"Filled {numeric_cells_filled} numeric blank(s) using '{numeric_fill_strategy}': {', '.join(filled_cols[:5])}.")
        else:
            actions_taken.append(f"Numeric fill '{numeric_fill_strategy}': no blank numeric cells found.")

    rows_after = int(len(out))
    missing_after = int(out.isna().sum().sum())
    dup_after = int(out.duplicated().sum()) if rows_after > 0 else 0
    col_count = max(int(len(out.columns)), 1)
    completeness = 1.0 - (missing_after / max(rows_after * col_count, 1))
    dup_penalty = min(0.25, (dup_after / max(rows_after, 1)) * 0.5)
    quality_after = round(float(np.clip((completeness - dup_penalty) * 100.0, 0.0, 100.0)), 1)

    return {
        "df_cleaned": out,
        "summary": {
            "rows_before": rows_before,
            "rows_after": rows_after,
            "rows_removed": rows_before - rows_after,
            "duplicates_before": dup_before,
            "duplicates_after": dup_after,
            "duplicates_removed": duplicates_removed,
            "missing_cells_before": missing_before,
            "missing_cells_after": missing_after,
            "missing_dates_dropped": missing_dates_dropped,
            "missing_revenue_dropped": missing_revenue_dropped,
            "cells_trimmed": cells_trimmed,
            "numeric_cells_filled": numeric_cells_filled,
            "data_quality_score_after": quality_after,
            "actions_taken": actions_taken,
        },
    }
