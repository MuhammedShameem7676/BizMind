from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from app.engine.analytics import compute_dashboard_summary
from app.engine.anomalies import detect_business_anomalies
from app.engine.customers import compute_customer_intelligence
from app.engine.financial import compute_financial_intelligence
from app.engine.inventory import compute_inventory_optimization


def generate_grounded_insights(
    db: Session,
    business_id: str,
    industry: str = "other",
) -> Dict[str, Any]:
    """
    Generate evidence-grounded business insights purely from calculated metrics.
    Every single insight includes title, explanation, numerical evidence, time period,
    business impact, recommended action, priority, confidence, and drill-down link.
    """
    dash = compute_dashboard_summary(db, business_id, granularity="monthly")
    if not dash.get("has_data"):
        return {
            "has_data": False,
            "insights": [],
            "message": "Upload a dataset to generate evidence-grounded business insights.",
        }

    insights: List[Dict[str, Any]] = []
    date_range = dash.get("provenance", {}).get("date_range")
    period_label = f"{date_range['start']} to {date_range['end']}" if date_range else "Full uploaded dataset"
    sources = dash.get("provenance", {}).get("sources", [])
    primary_source = f"{sources[0]['filename']} · {sources[0]['sheet_name']}" if sources else "Uploaded dataset"

    # 1. Revenue trend (compare last two periods if available)
    trends = dash.get("trends", [])
    if len(trends) >= 2:
        prev = trends[-2]
        curr = trends[-1]
        if prev["revenue"] > 0:
            chg = (curr["revenue"] - prev["revenue"]) / prev["revenue"] * 100.0
            if abs(chg) >= 3.0:
                is_growth = chg > 0
                insights.append({
                    "id": "rev-trend-mom",
                    "category": "Revenue Trend",
                    "title": f"Revenue {'grew' if is_growth else 'declined'} {abs(chg):.1f}% in {curr['period']}",
                    "explanation": (
                        f"Total revenue moved from {prev['revenue']:,.2f} in {prev['period']} "
                        f"to {curr['revenue']:,.2f} in {curr['period']} ({curr['revenue'] - prev['revenue']:+,.2f})."
                    ),
                    "evidence": [
                        {"label": prev["period"], "value": f"{prev['revenue']:,.2f}"},
                        {"label": curr["period"], "value": f"{curr['revenue']:,.2f}"},
                        {"label": "Change", "value": f"{chg:+.1f}%"},
                    ],
                    "time_period": f"{prev['period']} vs {curr['period']}",
                    "business_impact": "Positive momentum — sustain winning channels." if is_growth else "Immediate cash/profit drag if trend persists.",
                    "recommended_action": (
                        "Double down on top-performing categories driving this increase and verify stock cover for the next cycle."
                        if is_growth
                        else "Inspect which products or customer segments slowed in the latest period and review pricing/promotions."
                    ),
                    "priority": "medium" if is_growth else "high",
                    "confidence": "High (direct calculation)",
                    "source": primary_source,
                    "drill_down": {"filter_type": "date", "filter_value": curr["period"]},
                })

    # 2. Top-performing and lowest-margin / slow products
    prods = dash.get("top_products", [])
    total_rev = (dash.get("kpis", {}).get("revenue") or {}).get("value") or 0.0
    if prods and total_rev > 0:
        top = prods[0]
        share = top["revenue"] / total_rev * 100.0
        insights.append({
            "id": "top-product-concentration",
            "category": "Product Performance",
            "title": f"'{top['product']}' is your #1 revenue driver ({share:.1f}% share)",
            "explanation": (
                f"'{top['product']}' generated {top['revenue']:,.2f} across {top['records']} record(s)"
                + (f" with a {top['margin_pct']:.1f}% gross margin." if top.get("margin_pct") is not None else ".")
            ),
            "evidence": [
                {"label": "Product Revenue", "value": f"{top['revenue']:,.2f}"},
                {"label": "Share of Total", "value": f"{share:.1f}%"},
                {"label": "Units", "value": f"{top['quantity']:,.0f}" if top.get("quantity") is not None else "N/A"},
            ],
            "time_period": period_label,
            "business_impact": "High concentration risk if stock runs out" if share > 20 else "Strong anchor item for cross-selling.",
            "recommended_action": "Ensure uninterrupted stock/supply for this item and bundle it with slower-moving complementary items.",
            "priority": "high" if share > 25 else "medium",
            "confidence": "High (direct aggregation)",
            "source": primary_source,
            "drill_down": {"filter_type": "product", "filter_value": top["product"]},
        })

        # Margin opportunity check
        with_margin = [p for p in prods if p.get("margin_pct") is not None and p["revenue"] > 0]
        if len(with_margin) >= 3:
            low_m = min(with_margin, key=lambda x: x["margin_pct"])
            high_m = max(with_margin, key=lambda x: x["margin_pct"])
            if high_m["margin_pct"] - low_m["margin_pct"] >= 12:
                insights.append({
                    "id": "margin-spread-opportunity",
                    "category": "Profitability Opportunity",
                    "title": f"Wide margin gap: {high_m['margin_pct']:.1f}% vs {low_m['margin_pct']:.1f}% across top items",
                    "explanation": (
                        f"'{high_m['product']}' earns {high_m['margin_pct']:.1f}% gross margin while "
                        f"'{low_m['product']}' earns only {low_m['margin_pct']:.1f}% despite generating {low_m['revenue']:,.2f} in sales."
                    ),
                    "evidence": [
                        {"label": f"{high_m['product']} Margin", "value": f"{high_m['margin_pct']:.1f}%"},
                        {"label": f"{low_m['product']} Margin", "value": f"{low_m['margin_pct']:.1f}%"},
                        {"label": "Spread", "value": f"{high_m['margin_pct'] - low_m['margin_pct']:.1f} pts"},
                    ],
                    "time_period": period_label,
                    "business_impact": "Rebalancing mix or renegotiating supplier costs can lift net profit without needing more traffic.",
                    "recommended_action": f"Test a modest 3–5% price lift or supplier discount on '{low_m['product']}', and promote '{high_m['product']}'.",
                    "priority": "high",
                    "confidence": "High (direct COGS calculation)",
                    "source": primary_source,
                    "drill_down": {"filter_type": "product", "filter_value": low_m["product"]},
                })

    # 3. Category performance
    cats = dash.get("category_performance", [])
    if len(cats) >= 2:
        c_top = cats[0]
        c_bot = cats[-1]
        insights.append({
            "id": "category-mix",
            "category": "Growth Opportunity",
            "title": f"'{c_top['category']}' leads at {c_top['share_pct']:.1f}% while '{c_bot['category']}' trails at {c_bot['share_pct']:.1f}%",
            "explanation": (
                f"Top category '{c_top['category']}' delivered {c_top['revenue']:,.2f} vs "
                f"{c_bot['revenue']:,.2f} for '{c_bot['category']}'."
            ),
            "evidence": [
                {"label": c_top["category"], "value": f"{c_top['revenue']:,.2f} ({c_top['share_pct']:.1f}%)"},
                {"label": c_bot["category"], "value": f"{c_bot['revenue']:,.2f} ({c_bot['share_pct']:.1f}%)"},
            ],
            "time_period": period_label,
            "business_impact": "Optimizing shelf/menu/production capacity toward higher-return categories boosts capital efficiency.",
            "recommended_action": f"Review whether '{c_bot['category']}' is seasonal or over-assorted; trial markdowns or refocus budget on '{c_top['category']}'.",
            "priority": "low",
            "confidence": "High (direct aggregation)",
            "source": primary_source,
            "drill_down": {"filter_type": "category", "filter_value": c_bot["category"]},
        })

    # 4. Financial & Expense insight
    fin = compute_financial_intelligence(db, business_id)
    if fin.get("available"):
        pnl = fin["pnl_statement"]
        exp_b = fin.get("expense_breakdown", [])
        if exp_b:
            top_e = exp_b[0]
            insights.append({
                "id": "top-expense-driver",
                "category": "Expense Control",
                "title": f"'{top_e['category']}' accounts for {top_e['share_pct']:.1f}% of operating expenses",
                "explanation": (
                    f"You spent {top_e['amount']:,.2f} on '{top_e['category']}' out of "
                    f"{(pnl.get('operating_expenses') or 0):,.2f} total recorded expenses."
                ),
                "evidence": [
                    {"label": top_e["category"], "value": f"{top_e['amount']:,.2f}"},
                    {"label": "Expense Share", "value": f"{top_e['share_pct']:.1f}%"},
                    {"label": "Est. 10% Savings", "value": f"{top_e['amount'] * 0.10:,.2f}"},
                ],
                "time_period": period_label,
                "business_impact": f"A 10% efficiency gain in '{top_e['category']}' flows directly to bottom-line profit (+{top_e['amount']*0.10:,.2f}).",
                "recommended_action": f"Use the What-If Simulator to model a 5–10% reduction in '{top_e['category']}' and audit top vendor contracts.",
                "priority": "high" if top_e["share_pct"] >= 30 else "medium",
                "confidence": "High (direct expense ledger)",
                "source": "Expenses dataset",
                "drill_down": {"filter_type": "expense_category", "filter_value": top_e["category"]},
            })

    # 5. Inventory / Resource risks
    inv = compute_inventory_optimization(db, business_id, industry=industry)
    if inv.get("available"):
        s = inv["summary"]
        if s["stockout_risks"] > 0:
            risky_names = [i["item"] for i in inv["items"] if i["status"] == "stockout_risk"][:3]
            insights.append({
                "id": "inventory-stockout-risk",
                "category": "Inventory Risk",
                "title": f"{s['stockout_risks']} item(s) are below reorder point / at stockout risk",
                "explanation": f"Critical items include: {', '.join(risky_names)}.",
                "evidence": [
                    {"label": "At Risk SKUs", "value": str(s["stockout_risks"])},
                    {"label": "Overstock SKUs", "value": str(s["overstock_risks"])},
                    {"label": "Est. Reorder Cost", "value": f"{s['total_suggested_order_cost']:,.2f}"},
                ],
                "time_period": "Current snapshot vs demand rate",
                "business_impact": "Stockouts directly cause lost sales and customer churn.",
                "recommended_action": "Open Inventory & Resources to review calculated safety-stock reorder quantities and issue purchase orders.",
                "priority": "high",
                "confidence": "Moderate-High (demand + lead-time model)",
                "source": ", ".join(inv.get("sources", [])),
                "drill_down": None,
            })

        ops = inv.get("operations_summary", {})
        if ops.get("wastage_rate_pct") and ops["wastage_rate_pct"] >= 3.0:
            insights.append({
                "id": "operational-wastage",
                "category": "Operational Inefficiency",
                "title": f"Recorded wastage rate is {ops['wastage_rate_pct']:.1f}%",
                "explanation": f"Total wastage of {ops['total_wastage']:,.2f} units detected relative to total output.",
                "evidence": [
                    {"label": "Total Wastage", "value": f"{ops['total_wastage']:,.2f}"},
                    {"label": "Wastage Rate", "value": f"{ops['wastage_rate_pct']:.1f}%"},
                ],
                "time_period": period_label,
                "business_impact": "Direct loss of raw materials, food cost, or production margin.",
                "recommended_action": "Focus root-cause checks on top-wasted items in the Resources module and tighten batch prep quantities.",
                "priority": "high" if ops["wastage_rate_pct"] >= 6.0 else "medium",
                "confidence": "High (direct operational log)",
                "source": ", ".join(inv.get("sources", [])),
                "drill_down": None,
            })

    # 6. Customer retention risks
    cust = compute_customer_intelligence(db, business_id)
    if cust.get("available"):
        cs = cust["summary"]
        if cs["inactive_at_risk"] > 0:
            pct_risk = cs["inactive_at_risk"] / max(cs["total_customers"], 1) * 100.0
            insights.append({
                "id": "customer-churn-risk",
                "category": "Customer Retention",
                "title": f"{cs['inactive_at_risk']} customer(s) ({pct_risk:.1f}%) show elevated inactivity / churn risk",
                "explanation": (
                    f"Repeat purchase rate is {cs['repeat_rate_pct']:.1f}%. "
                    f"{cs['inactive_at_risk']} customers have not purchased within the inactivity threshold ({cust.get('inactive_threshold_days')} days)."
                ),
                "evidence": [
                    {"label": "Total Customers", "value": str(cs["total_customers"])},
                    {"label": "Repeat Rate", "value": f"{cs['repeat_rate_pct']:.1f}%"},
                    {"label": "At-Risk Inactive", "value": str(cs["inactive_at_risk"])},
                ],
                "time_period": period_label,
                "business_impact": "Retaining existing customers is typically far more cost-effective than acquiring new ones.",
                "recommended_action": "Launch a targeted reactivation campaign prioritizing At-Risk customers with high historical spend.",
                "priority": "medium" if pct_risk < 35 else "high",
                "confidence": "Moderate-High (RFM recency model)",
                "source": cust.get("source", primary_source),
                "drill_down": None,
            })

    # 7. Anomaly highlight
    anom = detect_business_anomalies(db, business_id)
    if anom.get("total_anomalies", 0) > 0:
        high_c = anom["high_severity_count"]
        top_a = anom["anomalies"][0]
        insights.append({
            "id": "anomaly-highlight",
            "category": "Unusual Patterns",
            "title": f"{anom['total_anomalies']} statistical anomaly(ies) detected ({high_c} high-severity)",
            "explanation": (
                f"Largest signal: {top_a['metric']} on {top_a['date']} observed at {top_a['observed_value']:,.2f} "
                f"(expected {top_a['expected_range']}, deviation {top_a['deviation_pct']:+.1f}%)."
            ),
            "evidence": [
                {"label": "Observed", "value": f"{top_a['observed_value']:,.2f}"},
                {"label": "Expected Range", "value": top_a["expected_range"]},
                {"label": "Method", "value": top_a["method"]},
            ],
            "time_period": period_label,
            "business_impact": "May indicate data entry errors, unusual expense spikes, or bulk demand opportunities.",
            "recommended_action": "Investigate anomalies in the Anomaly Detection view (remember: statistical outlier ≠ fraud).",
            "priority": "high" if high_c > 0 else "medium",
            "confidence": "Statistical (Isolation Forest / Z-score)",
            "source": top_a.get("source", primary_source),
            "drill_down": {"filter_type": "date", "filter_value": top_a["date"]} if top_a.get("date") not in (None, "N/A") else None,
        })

    # Order high -> medium -> low
    p_rank = {"high": 0, "medium": 1, "low": 2}
    insights.sort(key=lambda i: p_rank.get(i["priority"], 3))

    return {
        "has_data": True,
        "count": len(insights),
        "period": period_label,
        "provenance": dash.get("provenance", {}),
        "insights": insights,
    }
