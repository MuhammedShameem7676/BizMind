from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd
import pandera.pandas as pa

from app.engine.ingestion import parse_numeric_series


def validate_sheet(df: pd.DataFrame, concept_map: Dict[str, str]) -> Dict[str, Any]:
    """
    Validate a processed sheet using Pandera checks plus business-rule audits.
    Never discards records — reports warnings & errors transparently.
    """
    checks: List[Dict[str, Any]] = []
    warnings: List[str] = []
    errors: List[str] = []

    row_count = len(df)
    if row_count == 0:
        return {
            "passed": False,
            "status": "error",
            "score": 0.0,
            "checks": [{"name": "Non-empty sheet", "status": "fail", "detail": "Sheet contains 0 rows."}],
            "warnings": [],
            "errors": ["Sheet is empty."],
        }

    # Duplicate check
    dup_count = int(df.duplicated().sum())
    checks.append({
        "name": "Duplicate rows",
        "status": "pass" if dup_count == 0 else "warn",
        "detail": "No exact duplicate rows found." if dup_count == 0 else f"{dup_count} exact duplicate row(s) detected. Preserved in raw copy; review before aggregation.",
    })
    if dup_count > 0:
        warnings.append(f"{dup_count} exact duplicate rows detected.")

    # Missingness check
    missing_total = int(df.isna().sum().sum())
    miss_pct = round(missing_total / max(row_count * len(df.columns), 1) * 100.0, 2)
    checks.append({
        "name": "Completeness",
        "status": "pass" if miss_pct < 5 else ("warn" if miss_pct < 20 else "fail"),
        "detail": f"{100 - miss_pct:.1f}% non-null cells ({missing_total} missing).",
    })
    if miss_pct >= 5:
        warnings.append(f"{miss_pct}% of cells are missing. Missing values are NOT silently converted to zero.")

    # Pandera schema checks on mapped numeric & date concepts
    rev_col = concept_map.get("revenue")
    qty_col = concept_map.get("quantity")
    cost_col = concept_map.get("purchase_cost")
    exp_col = concept_map.get("expense_amount")
    stock_col = concept_map.get("stock_quantity")
    date_col = concept_map.get("date")

    pa_columns: Dict[str, pa.Column] = {}
    df_test = pd.DataFrame(index=df.index)

    for label, col_name, non_neg in [
        ("Revenue", rev_col, True),
        ("Quantity", qty_col, False),  # Returns can be negative, warn instead
        ("Purchase Cost", cost_col, True),
        ("Expense Amount", exp_col, True),
        ("Stock Quantity", stock_col, False),
    ]:
        if col_name and col_name in df.columns:
            parsed = parse_numeric_series(df[col_name])
            bad_parse = int(df[col_name].notna().sum() - parsed.notna().sum())
            if bad_parse > 0:
                warnings.append(f"{label} ('{col_name}') has {bad_parse} non-numeric value(s).")
                checks.append({
                    "name": f"{label} numeric parsing",
                    "status": "warn",
                    "detail": f"{bad_parse} value(s) could not be parsed as numbers.",
                })
            df_test[col_name] = parsed
            neg_count = int((parsed < 0).sum())
            if neg_count > 0:
                msg = f"{label} ('{col_name}') contains {neg_count} negative value(s) (possibly refunds/adjustments)."
                warnings.append(msg)
                checks.append({"name": f"{label} range", "status": "warn", "detail": msg})
            elif non_neg:
                pa_columns[col_name] = pa.Column(
                    float,
                    checks=pa.Check.ge(0, error=f"{label} must be >= 0"),
                    nullable=True,
                    coerce=True,
                )
                checks.append({
                    "name": f"{label} range",
                    "status": "pass",
                    "detail": f"All {int(parsed.notna().sum())} valid values are non-negative.",
                })

    if date_col and date_col in df.columns:
        dt = pd.to_datetime(df[date_col], errors="coerce", format="mixed")
        bad_dt = int(df[date_col].notna().sum() - dt.notna().sum())
        if bad_dt == 0 and dt.notna().sum() > 0:
            checks.append({
                "name": "Date parsing",
                "status": "pass",
                "detail": f"All {int(dt.notna().sum())} dates parsed ({dt.min().date()} to {dt.max().date()}).",
            })
        elif bad_dt > 0:
            warnings.append(f"Date column ('{date_col}') has {bad_dt} unparseable value(s).")
            checks.append({
                "name": "Date parsing",
                "status": "warn",
                "detail": f"{bad_dt} value(s) could not be parsed as dates.",
            })

    # Run Pandera validation
    pandera_ok = True
    if pa_columns:
        try:
            schema = pa.DataFrameSchema(pa_columns, strict=False)
            schema.validate(df_test, lazy=True)
        except pa.errors.SchemaErrors as exc:
            pandera_ok = False
            errors.append(f"Schema validation flagged {len(exc.failure_cases)} cell issue(s).")

    # Transaction ID uniqueness check
    txn_col = concept_map.get("transaction_id")
    if txn_col and txn_col in df.columns:
        dup_ids = int(df[txn_col].dropna().duplicated().sum())
        if dup_ids > 0:
            checks.append({
                "name": "Transaction ID uniqueness",
                "status": "warn",
                "detail": f"{dup_ids} repeated '{txn_col}' entries (may represent multi-line baskets/orders).",
            })
        else:
            checks.append({
                "name": "Transaction ID uniqueness",
                "status": "pass",
                "detail": f"All transaction IDs in '{txn_col}' are unique.",
            })

    fail_count = sum(1 for c in checks if c["status"] == "fail")
    warn_count = sum(1 for c in checks if c["status"] == "warn")
    score = round(max(0.0, 100.0 - fail_count * 25.0 - warn_count * 6.0 - min(20.0, miss_pct)), 1)

    return {
        "passed": fail_count == 0 and pandera_ok,
        "status": "valid" if (fail_count == 0 and warn_count == 0) else ("warnings" if fail_count == 0 else "error"),
        "score": score,
        "pandera_checked_columns": list(pa_columns.keys()),
        "checks": checks,
        "warnings": warnings,
        "errors": errors,
    }
