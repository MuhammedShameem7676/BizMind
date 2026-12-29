from __future__ import annotations

import re
from typing import Any, Dict, List


INDUSTRY_PROFILES: Dict[str, Dict[str, Any]] = {
    "retail": {
        "label": "Retail / Supermarket",
        "resource_label": "Product Inventory",
        "focus_metrics": ["Sales trends", "Product performance", "Inventory turnover", "Customer segmentation", "Demand prediction"],
    },
    "restaurant": {
        "label": "Restaurant / Food Service",
        "resource_label": "Ingredients & Wastage",
        "focus_metrics": ["Daily orders", "Food cost", "Menu performance", "Ingredient consumption", "Waste patterns", "Demand prediction"],
    },
    "textile": {
        "label": "Textile / Apparel",
        "resource_label": "SKU & Variant Stock",
        "focus_metrics": ["Product category performance", "Size & color demand", "Inventory turnover", "Seasonal trends", "Sales forecasting"],
    },
    "manufacturing": {
        "label": "Manufacturing",
        "resource_label": "Raw Materials & Production",
        "focus_metrics": ["Production trends", "Raw material consumption", "Resource utilization", "Production cost", "Operational inefficiencies"],
    },
    "service": {
        "label": "Service Business",
        "resource_label": "Employee & Resource Utilization",
        "focus_metrics": ["Revenue trends", "Service demand", "Customer retention", "Employee utilization", "Operational performance"],
    },
    "other": {
        "label": "General MSME",
        "resource_label": "Resources & Operations",
        "focus_metrics": ["Revenue & expenses", "Trends", "Forecasting", "Anomaly detection"],
    },
}


def detect_industry_from_data(
    business_name: str,
    explicit_industry: str,
    all_concepts: set[str],
    sheet_names: List[str],
    sample_values: List[str],
) -> str:
    if explicit_industry and explicit_industry not in ("auto", ""):
        return explicit_industry if explicit_industry in INDUSTRY_PROFILES else "other"

    blob = " ".join([business_name] + sheet_names + sample_values[:120]).lower()
    scores = {k: 0 for k in ("retail", "restaurant", "textile", "manufacturing", "service")}

    if re.search(r"dish|menu|bistro|restaurant|cafe|food|kitchen|beverage|starter|dessert|wastage|plate|table", blob):
        scores["restaurant"] += 4
    if re.search(r"fabric|silk|cotton|shirt|kurta|saree|denim|garment|apparel|textile|loom|size|colour|color|xl|xxl", blob):
        scores["textile"] += 4
    if {"size", "color"} & all_concepts:
        scores["textile"] += 3
    if re.search(r"batch|plant|factory|manufactur|raw.?material|machine|cnc|bolt|steel|scrap|yield|shift|assembly", blob):
        scores["manufacturing"] += 4
    if "production_quantity" in all_concepts:
        scores["manufacturing"] += 4
    if re.search(r"supermarket|mart|grocery|dairy|beverage|snack|bakery|pos|barcode|aisle|retail|store", blob):
        scores["retail"] += 4
    if re.search(r"consult|agency|service|client|retainer|hours|billable|appointment|salon|clinic|repair", blob):
        scores["service"] += 3
    if "working_hours" in all_concepts and "production_quantity" not in all_concepts:
        scores["service"] += 2

    best, val = max(scores.items(), key=lambda x: x[1])
    return best if val >= 2 else "other"


def compute_available_modules(
    all_concepts: set[str],
    sheet_categories: set[str],
    total_sales_rows: int,
    has_date_series: bool,
    distinct_dates: int,
    industry: str,
) -> List[Dict[str, Any]]:
    """Dynamically determine which BI modules are supported by actual uploaded data."""
    def mod(key: str, title: str, available: bool, reason: str, missing: List[str] | None = None):
        return {
            "key": key,
            "title": title,
            "available": available,
            "reason": reason,
            "missing_data": missing or [],
        }

    has_rev = "revenue" in all_concepts or ("selling_price" in all_concepts and "quantity" in all_concepts)
    has_cost = "purchase_cost" in all_concepts
    has_exp = "expense_amount" in all_concepts or "expenses" in sheet_categories
    has_cust = "customer_id" in all_concepts
    has_inv = bool({"stock_quantity", "reorder_level"} & all_concepts) or "inventory" in sheet_categories
    has_prod_qty = "production_quantity" in all_concepts
    has_hrs = "working_hours" in all_concepts
    has_waste = "wastage" in all_concepts
    has_variants = bool({"size", "color"} & all_concepts)

    res_label = INDUSTRY_PROFILES.get(industry, INDUSTRY_PROFILES["other"])["resource_label"]

    modules = [
        mod(
            "dashboard",
            "Business Overview",
            has_rev or has_exp or has_prod_qty,
            "Calculated from uploaded financial, sales, or operational records."
            if (has_rev or has_exp or has_prod_qty)
            else "Upload a dataset with Revenue, Expenses, or Production Quantity.",
            [] if (has_rev or has_exp or has_prod_qty) else ["Revenue / Amount or Expenses"],
        ),
        mod(
            "forecasting",
            "ML Demand & Revenue Forecasting",
            has_date_series and (has_rev or "quantity" in all_concepts or has_prod_qty) and distinct_dates >= 10,
            f"Ready with {distinct_dates} distinct historical dates for chronological train/test validation."
            if (has_date_series and distinct_dates >= 10)
            else f"Requires Date + numeric metric with at least 10 distinct dates (found {distinct_dates}).",
            [] if (has_date_series and distinct_dates >= 10) else ["Date column", "Revenue or Quantity", "≥ 10 time periods"],
        ),
        mod(
            "anomalies",
            "Anomaly Detection",
            (has_rev or has_exp or has_prod_qty or has_waste) and total_sales_rows >= 10,
            "Isolation Forest, Z-score & rolling baseline detection enabled."
            if ((has_rev or has_exp or has_prod_qty or has_waste) and total_sales_rows >= 10)
            else "Requires at least 10 numeric transaction, expense, or operational records.",
            [] if total_sales_rows >= 10 else ["≥ 10 records with numeric values"],
        ),
        mod(
            "customers",
            "Customer Intelligence & RFM",
            has_cust and has_rev,
            "RFM scoring, clustering, CLV estimation, and churn-risk indicators enabled."
            if (has_cust and has_rev)
            else "Upload a dataset containing Customer ID/Name along with Date and Revenue.",
            [] if (has_cust and has_rev) else ["Customer ID", "Revenue / Order Amount"],
        ),
        mod(
            "inventory",
            res_label,
            has_inv or has_prod_qty or has_hrs or has_waste,
            f"Tailored {res_label.lower()} optimization enabled for {INDUSTRY_PROFILES.get(industry, INDUSTRY_PROFILES['other'])['label']}."
            if (has_inv or has_prod_qty or has_hrs or has_waste)
            else "Upload Stock Quantity, Reorder Level, Wastage, Production Output, or Working Hours.",
            [] if (has_inv or has_prod_qty or has_hrs or has_waste) else ["Stock Quantity", "Reorder Level", "or Operational Output/Hours"],
        ),
        mod(
            "finance",
            "Financial Intelligence & Profit",
            has_rev or has_exp,
            (
                "Full P&L separation (Revenue, COGS, Gross Profit, OpEx, Net Profit)."
                if (has_rev and (has_cost or has_exp))
                else "Partial financial view (upload Purchase Cost and/or Expenses for full Net Profit & break-even)."
            ),
            [m for m, ok in [("Purchase Cost / COGS", has_cost), ("Operating Expenses", has_exp)] if not ok] if has_rev else ["Revenue", "Purchase Cost", "Expenses"],
        ),
        mod(
            "variants",
            "Size & Color Variant Analytics",
            has_variants and has_rev,
            "Variant demand matrix enabled for apparel/textile SKUs." if (has_variants and has_rev) else "Not detected (optional for textile/apparel businesses).",
            [] if has_variants else ["Size", "Color"],
        ),
        mod(
            "simulator",
            "What-If Business Simulator",
            has_rev or has_exp,
            "Interactive scenario planning anchored to historical actuals." if (has_rev or has_exp) else "Upload Revenue or Expense data first.",
            [] if (has_rev or has_exp) else ["Revenue / Expenses"],
        ),
    ]
    return modules
