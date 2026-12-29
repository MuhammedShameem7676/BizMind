from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


CANONICAL_CONCEPTS: List[Dict[str, str]] = [
    {"id": "date", "label": "Date / Timestamp", "group": "Time"},
    {"id": "product", "label": "Product / Item / Dish / Service", "group": "Catalog"},
    {"id": "product_category", "label": "Product Category / Group", "group": "Catalog"},
    {"id": "quantity", "label": "Quantity Sold / Units", "group": "Sales"},
    {"id": "revenue", "label": "Revenue / Total Sales Amount", "group": "Financial"},
    {"id": "selling_price", "label": "Selling Price (Unit)", "group": "Financial"},
    {"id": "purchase_cost", "label": "Purchase Cost / COGS / Unit Cost", "group": "Financial"},
    {"id": "customer_id", "label": "Customer ID / Name", "group": "Customer"},
    {"id": "order_id", "label": "Order ID / Invoice No", "group": "Identifier"},
    {"id": "transaction_id", "label": "Transaction ID / Bill No", "group": "Identifier"},
    {"id": "stock_quantity", "label": "Stock Quantity / On Hand", "group": "Inventory"},
    {"id": "reorder_level", "label": "Reorder Level / Min Stock", "group": "Inventory"},
    {"id": "lead_time_days", "label": "Supplier Lead Time (Days)", "group": "Inventory"},
    {"id": "supplier", "label": "Supplier / Vendor", "group": "Supply Chain"},
    {"id": "expense_category", "label": "Expense Category", "group": "Expenses"},
    {"id": "expense_amount", "label": "Expense Amount", "group": "Expenses"},
    {"id": "employee_id", "label": "Employee ID / Staff", "group": "Operations"},
    {"id": "production_quantity", "label": "Production Quantity / Output", "group": "Manufacturing"},
    {"id": "working_hours", "label": "Working Hours / Shift Hours", "group": "Operations"},
    {"id": "wastage", "label": "Wastage / Scrap / Loss", "group": "Operations"},
    {"id": "size", "label": "Size / Variant", "group": "Attributes"},
    {"id": "color", "label": "Color / Shade", "group": "Attributes"},
    {"id": "other", "label": "Other / Custom Field", "group": "Other"},
]

DATASET_CATEGORIES: List[str] = [
    "sales",
    "orders",
    "inventory",
    "customers",
    "expenses",
    "finance",
    "suppliers",
    "employees",
    "production",
    "operations",
    "marketing",
    "other",
]


# Ordered patterns: (concept, regex_patterns, dtype_preference, boost)
CONCEPT_PATTERNS: List[Tuple[str, List[str], str, float]] = [
    (
        "date",
        [
            r"^date$", r"\b(dt|date|timestamp|time|datetime|day|month|period|bill_dt|inv_dt|txn_dt|order_dt|sale_dt|prod_dt|created_at|posted_at)\b",
            r"(order|sale|invoice|bill|txn|transaction|expense|entry|batch|prod|purchase|payment|dispatch)_?(date|dt|time)",
        ],
        "datetime",
        0.95,
    ),
    (
        "transaction_id",
        [
            r"(txn|transaction|receipt|bill|ticket|payment|voucher|slip)_?(id|no|num|number|code|ref)",
            r"^(txn|bill|receipt|ticket)id$",
        ],
        "id",
        0.93,
    ),
    (
        "order_id",
        [
            r"(order|invoice|inv|po|so|kot|check)_?(id|no|num|number|code|ref)",
            r"^(invoice|inv|order)id$",
            r"^inv$",
        ],
        "id",
        0.92,
    ),
    (
        "customer_id",
        [
            r"(cust|customer|client|buyer|guest|member|patron|account)_?(id|no|num|code|ref|name)?$",
            r"^(cust|client|member|guest)$",
        ],
        "any",
        0.90,
    ),
    (
        "employee_id",
        [
            r"(emp|employee|staff|worker|operator|technician|waiter|cashier|server)_?(id|no|code|name)?$",
        ],
        "any",
        0.89,
    ),
    (
        "supplier",
        [
            r"(supplier|vendor|distributor|wholesaler|maker|mill)_?(name|id|code|nm)?$",
            r"^(supplier|vendor|mill)$",
        ],
        "text",
        0.88,
    ),
    (
        "lead_time_days",
        [
            r"lead_?time", r"delivery_?days", r"restock_?days", r"tat_?days",
        ],
        "numeric",
        0.90,
    ),
    (
        "reorder_level",
        [
            r"(reorder|min_?stock|min_?lvl|min_?level|safety_?stock|threshold|par_?level|rol)",
        ],
        "numeric",
        0.91,
    ),
    (
        "stock_quantity",
        [
            r"(?<!min_)(?<!safety_)(stock(?!_?(?:code|id|no|num|sku|ref|name|desc))|on_?hand|qty_?avail|available_?qty|closing_?stock|closing_?bal|inv_?qty|current_?stock|soh|balance_?qty|in_?stock|raw_?stock)",
        ],
        "numeric",
        0.91,
    ),
    (
        "wastage",
        [
            r"(waste|wastage|scrap|spoil|spoilage|reject|rejected|defect|shrink|loss_?qty|damage)",
        ],
        "numeric",
        0.88,
    ),
    (
        "production_quantity",
        [
            r"(prod|production|output|manufactured|made|produced|batch|yield|finished)_?(qty|quantity|units|pcs|count|wt|kg)?$",
            r"^output$",
        ],
        "numeric",
        0.88,
    ),
    (
        "working_hours",
        [
            r"(work|working|shift|labor|labour|machine|run|op|operating|staff|hrs)_?(hrs|hours|hr|time|duration)",
            r"^(hours|hrs|shift_hrs|downtime_hrs)$",
        ],
        "numeric",
        0.88,
    ),
    (
        "expense_category",
        [
            r"(exp|expense|cost|spend|overhead|ledger)_?(cat|category|type|head|group|label|name)$",
            r"^(account_head|cost_center|category_exp)$",
        ],
        "text",
        0.91,
    ),
    (
        "expense_amount",
        [
            r"(exp|expense|spend|overhead|opex|payout|paid|cost_?amt)_?(amt|amount|val|value|total|usd|inr)?$",
            r"^(expense|expenses|opex|spend)$",
        ],
        "numeric",
        0.90,
    ),
    (
        "product_category",
        [
            r"(prod|product|item|menu|dish|garment|fabric|sku|merch|dept)_?(cat|category|group|class|dept|department|type|section|line)$",
            r"^(category|cat|dept|department|group|segment|section|cuisine|collection|family)$",
        ],
        "text",
        0.89,
    ),
    (
        "size",
        [
            r"^(size|sz|garment_size|variant_size|dimension|fit)$",
            r"_size$",
        ],
        "text",
        0.87,
    ),
    (
        "color",
        [
            r"^(color|colour|shade|hue|dye|tint|clr)$",
            r"_(color|colour|shade)$",
        ],
        "text",
        0.87,
    ),
    (
        "product",
        [
            r"(prod|product|item|sku|dish|menu_?item|material|raw_?mat|ingredient|article|garment|fabric|service|part|style)_?(name|title|desc|description|code|nm|style)?$",
            r"^(product|item|sku|dish|menu|material|ingredient|service|part|article|goods|style|garment_?style|fabric_?name)$",
        ],
        "text",
        0.85,
    ),
    (
        "purchase_cost",
        [
            r"(purchase|buy|buying|cogs|food|material|raw|landed|mfg|manufacturing|batch|making|ingr)_?(cost|price|rate|amt|amount|val|cp)(?:_?(?:inr|usd|eur|gbp|rs))?$",
            r"unit_?(cost|cp|buy_?price|cost_?price)(?:_?(?:inr|usd|eur|gbp|rs))?$",
            r"^(cost|cogs|unit_cost|unit_cp|buy_price|cost_price|cp|food_cost|mat_cost|total_cost|making_cost)(?:_?(?:inr|usd|eur|gbp|rs))?$",
        ],
        "numeric",
        0.89,
    ),
    (
        "selling_price",
        [
            r"(sell|selling|unit|sale|list|retail|mrp|menu|tag|rate)_?(price|rate|sp)(?:_?(?:inr|usd|eur|gbp|rs))?$",
            r"^(price|unit_price|unit_sp|mrp|rate|sp|selling_price|tag_price|tariff)(?:_?(?:inr|usd|eur|gbp|rs))?$",
        ],
        "numeric",
        0.88,
    ),
    (
        "revenue",
        [
            r"(rev|revenue|gross_?sales?|net_?sales?|sales?_?amt|line_?total|grand_?total|gross_?amt|net_?amt|gross_?bill_?amt|net_?bill_?amt|bill_?total|bill_?amt|invoice_?amt|dispatch_?value|order_?value|invoice_?value|bill_?value|gross_?value|turnover|total_?price|ext_?price|amount|total)(?:_?(?:inr|usd|eur|gbp|rs))?$",
            r"^(sales|revenue|total|amount|value|subtotal|gross|net_rev|bill_amt|dispatch_val)(?:_?(?:inr|usd|eur|gbp|rs))?$",
        ],
        "numeric",
        0.88,
    ),
    (
        "quantity",
        [
            r"(qty|quantity|units?_?sold|items?_?sold|sold_?qty|order_?qty|sales?_?qty|units?|pcs|pieces|count|volume|consumed|usage|used_?qty|plates|covers|meters|mtrs|kg)$",
            r"^(qty|quantity|units|sold|volume|pcs|count|nos|plates|meters)$",
        ],
        "numeric",
        0.85,
    ),
]


def normalize_col_name(name: str) -> str:
    s = str(name).strip().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def infer_dtype(series: pd.Series) -> str:
    non_null = series.dropna()
    if len(non_null) == 0:
        return "empty"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_integer_dtype(series):
        return "integer"
    if pd.api.types.is_float_dtype(series):
        return "float"

    # Try parsing strings as dates
    sample = non_null.astype(str).str.strip().head(50)
    # Avoid parsing pure short numbers as dates
    looks_numeric = sample.str.match(r"^[$€£₹,\s\-+]?\d+([.,]\d+)?%?$").mean()
    if looks_numeric > 0.85:
        return "numeric_string"

    try:
        parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
        if parsed.notna().mean() >= 0.8:
            return "datetime_string"
    except Exception:
        pass

    return "string"


def suggest_column_concept(
    col_name: str,
    series: pd.Series,
    detected_dtype: str,
    sheet_name: str = "",
    memory: Optional[Dict[str, Tuple[str, Optional[str]]]] = None,
) -> Dict[str, Any]:
    norm = normalize_col_name(col_name)
    raw_lower = str(col_name).strip().lower()
    sheet_norm = normalize_col_name(sheet_name)

    # 1. Previously confirmed user mapping memory takes highest priority
    if memory and norm in memory:
        mem_concept, mem_label = memory[norm]
        return {
            "concept": mem_concept,
            "confidence": 0.98,
            "reasoning": f"Matched your previously confirmed mapping for '{col_name}'.",
            "custom_label": mem_label,
        }

    is_numeric = detected_dtype in ("integer", "float", "numeric_string")
    is_date = detected_dtype in ("datetime", "datetime_string")
    is_text = detected_dtype in ("string", "object")
    unique_ratio = float(series.nunique(dropna=True)) / max(int(series.notna().sum()), 1)

    best_concept = "other"
    best_score = 0.0
    best_reason = "No strong header or data-pattern match; review manually."

    # Strong date signal from actual values
    if is_date:
        score = 0.82
        for pat in CONCEPT_PATTERNS[0][1]:
            if re.search(pat, norm) or re.search(pat, raw_lower):
                score = 0.97
                break
        return {
            "concept": "date",
            "confidence": round(score, 2),
            "reasoning": "Values parse cleanly as dates/timestamps"
            + (" and column header matches date terminology." if score > 0.9 else "."),
            "custom_label": None,
        }

    # Check expense-sheet context disambiguation
    is_expense_sheet = bool(re.search(r"exp|spend|overhead|opex|ledger|cost", sheet_norm))
    is_inventory_sheet = bool(re.search(r"inv|stock|wh|warehouse|raw_?mat|ingred", sheet_norm))
    is_prod_sheet = bool(re.search(r"prod(?!uct)|mfg|manufactur|batch|plant|floor", sheet_norm))

    for concept, patterns, pref, base_conf in CONCEPT_PATTERNS:
        if concept == "date":
            continue
        matched_pat = None
        for pat in patterns:
            if re.search(pat, norm) or re.search(pat, raw_lower):
                matched_pat = pat
                break
        if not matched_pat:
            continue

        score = base_conf
        # Dtype alignment adjustment
        if pref == "numeric" and not is_numeric:
            score -= 0.45
        elif pref == "text" and is_numeric:
            score -= 0.35
        elif pref == "id":
            if unique_ratio > 0.25:
                score += 0.04
            elif unique_ratio < 0.05 and len(series) > 20:
                score -= 0.15

        # Context-aware disambiguation
        if is_expense_sheet:
            if concept == "revenue" and re.search(r"amt|amount|total|val", norm):
                score -= 0.35
            if concept == "expense_amount":
                score += 0.07
            if concept == "product_category" and re.search(r"cat|type|head", norm):
                score -= 0.30
            if concept == "expense_category":
                score += 0.07

        if is_inventory_sheet and concept == "quantity" and re.search(r"stock|avail|bal|on_?hand|qty", norm):
            score -= 0.15
        if is_inventory_sheet and concept == "stock_quantity" and not re.search(r"min_|reorder|safety_|par_|threshold", norm):
            score += 0.06
        if is_inventory_sheet and concept == "reorder_level":
            score += 0.06

        if is_prod_sheet and concept == "production_quantity":
            score += 0.06

        # Disambiguate category vs product
        if concept == "product_category" and unique_ratio > 0.6 and len(series) > 30:
            score -= 0.22
        if concept == "customer_id" and unique_ratio < 0.03 and len(series) > 100:
            score -= 0.12

        # Disambiguate selling_price vs revenue by value distribution if numeric
        if is_numeric and concept in ("revenue", "selling_price", "expense_amount"):
            if norm in ("price", "unit_price", "mrp", "rate", "sp"):
                if concept == "revenue":
                    score -= 0.25

        # Avoid mapping expense_category for generic "category" on non-expense sheets
        if concept == "expense_category" and not is_expense_sheet and norm in ("category", "cat", "type"):
            score -= 0.45

        if score > best_score:
            best_score = score
            best_concept = concept
            best_reason = (
                f"Header '{col_name}' matches {concept.replace('_', ' ')} pattern"
                + (f" and dtype is {detected_dtype}." if score >= 0.7 else f" (lower confidence due to {detected_dtype} type).")
            )

    # Secondary heuristics for unmatched headers
    if best_score < 0.45:
        if is_text and re.search(r"^(sku|item|desc|name|title)$", norm):
            best_concept = "product"
            best_score = 0.62
            best_reason = f"Text column '{col_name}' looks like an item or product identifier."
        elif is_text and unique_ratio >= 0.90 and len(series) >= 10:
            # Sample check for ID-like values
            vals = series.dropna().astype(str).head(20)
            if vals.str.match(r"^[A-Za-z]{1,5}[-_ ]?\d{2,}$").mean() > 0.6:
                best_concept = "transaction_id"
                best_score = 0.55
                best_reason = "High-cardinality alphanumeric codes resemble transaction/record IDs."
        else:
            best_concept = "other"
            best_score = max(best_score, 0.25)

    return {
        "concept": best_concept,
        "confidence": round(float(np.clip(best_score, 0.1, 0.99)), 2),
        "reasoning": best_reason,
        "custom_label": None,
    }


def classify_sheet_category(sheet_name: str, mapped_concepts: List[str]) -> Tuple[str, float]:
    s = normalize_col_name(sheet_name)
    cset = set(mapped_concepts)

    scores: Dict[str, float] = {cat: 0.0 for cat in DATASET_CATEGORIES}

    # Sheet name hints
    name_rules = [
        ("sales", r"sale|pos|billing|receipt|retail|revenue|invoice|txn|transact"),
        ("orders", r"order|kot|ticket|booking|dispatch|purchase_order"),
        ("inventory", r"inv|stock|warehouse|wh|sku_stock|ingredient|pantry|material_bal"),
        ("customers", r"cust|client|member|crm|guest|loyalty|buyer"),
        ("expenses", r"exp|spend|overhead|opex|bill_pay|cost_ledger|petty"),
        ("finance", r"finan|pnl|pl|profit|ledger|cash|balance|account"),
        ("suppliers", r"supp|vendor|po|procure|purchase"),
        ("employees", r"emp|staff|hr|payroll|attendance|shift"),
        ("production", r"prod(?!uct)|mfg|manufactur|batch|plant|factory|output|yield"),
        ("operations", r"ops|operat|waste|wastage|maint|utiliz|downtime"),
        ("marketing", r"mkt|market|campaign|ads|promo|lead"),
    ]
    for cat, pat in name_rules:
        if re.search(pat, s):
            scores[cat] += 0.50

    # Concept presence signals
    if {"revenue", "quantity"} & cset and {"product", "date"} & cset:
        scores["sales"] += 0.45
    if "order_id" in cset and "revenue" in cset:
        scores["orders"] += 0.30
        scores["sales"] += 0.25
    if "stock_quantity" in cset or "reorder_level" in cset:
        scores["inventory"] += 0.65
    if "expense_amount" in cset or "expense_category" in cset:
        scores["expenses"] += 0.70
    if "production_quantity" in cset or ("working_hours" in cset and "wastage" in cset):
        scores["production"] += 0.65
    if "wastage" in cset and "production_quantity" not in cset:
        scores["operations"] += 0.45
    if "employee_id" in cset and "working_hours" in cset:
        scores["employees"] += 0.45
        scores["operations"] += 0.25
    if "supplier" in cset and "lead_time_days" in cset:
        scores["suppliers"] += 0.40
        scores["inventory"] += 0.25
    if "customer_id" in cset and not ({"revenue", "stock_quantity", "expense_amount"} & cset):
        scores["customers"] += 0.60

    best_cat, best_score = max(scores.items(), key=lambda x: x[1])
    if best_score < 0.25:
        return "other", 0.30
    return best_cat, round(float(min(best_score, 0.99)), 2)


def discover_relationships(sheets_info: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Identify potential join keys across multiple sheets/datasets using canonical
    concepts AND actual value overlap. Never auto-merges unrelated datasets.
    """
    joinable_concepts = {"product", "customer_id", "order_id", "transaction_id", "supplier", "employee_id", "product_category"}
    relationships: List[Dict[str, Any]] = []

    for i in range(len(sheets_info)):
        for j in range(i + 1, len(sheets_info)):
            a = sheets_info[i]
            b = sheets_info[j]
            for ca in a["columns"]:
                concept = ca["confirmed_concept"]
                if concept not in joinable_concepts:
                    continue
                for cb in b["columns"]:
                    if cb["confirmed_concept"] != concept:
                        continue
                    vals_a = set(ca.get("sample_key_set", []))
                    vals_b = set(cb.get("sample_key_set", []))
                    if vals_a and vals_b:
                        overlap = len(vals_a & vals_b)
                        ratio = overlap / max(min(len(vals_a), len(vals_b)), 1)
                    else:
                        overlap = 0
                        ratio = 0.0

                    if ratio > 0.0 or ca["original_name"].lower() == cb["original_name"].lower():
                        conf = round(min(0.98, 0.45 + 0.53 * ratio), 2)
                        relationships.append({
                            "source_sheet_id": a["sheet_id"],
                            "source_label": f"{a['filename']} · {a['sheet_name']}",
                            "source_column": ca["original_name"],
                            "target_sheet_id": b["sheet_id"],
                            "target_label": f"{b['filename']} · {b['sheet_name']}",
                            "target_column": cb["original_name"],
                            "shared_concept": concept,
                            "overlap_count": overlap,
                            "overlap_ratio": round(ratio, 2),
                            "confidence": conf,
                            "relationship_type": "potential_join" if conf >= 0.6 else "weak_link",
                            "note": (
                                f"Strong value overlap ({int(ratio*100)}%) on '{concept}'."
                                if conf >= 0.6
                                else f"Columns share semantic concept '{concept}'; verify before joining."
                            ),
                        })

    relationships.sort(key=lambda r: r["confidence"], reverse=True)
    return relationships
