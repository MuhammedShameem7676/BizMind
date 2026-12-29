from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from app.engine.analytics import compute_dashboard_summary
from app.engine.anomalies import detect_business_anomalies
from app.engine.customers import compute_customer_intelligence
from app.engine.financial import compute_financial_intelligence, simulate_scenario
from app.engine.forecasting import generate_business_forecast
from app.engine.insights import generate_grounded_insights
from app.engine.inventory import compute_inventory_optimization


TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "name": "get_business_summary",
        "description": "Get overall KPIs, date range, and dataset sources for the business.",
        "parameters": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Optional ISO start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "Optional ISO end date YYYY-MM-DD"},
            },
        },
    },
    {
        "name": "get_revenue_metrics",
        "description": "Get revenue totals, transactions, average order value, and category share.",
        "parameters": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Optional ISO start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "Optional ISO end date YYYY-MM-DD"},
            },
        },
    },
    {
        "name": "get_profit_metrics",
        "description": "Get P&L breakdown: revenue, COGS, gross profit, operating expenses, net profit, margins, and break-even.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "get_top_products",
        "description": "Get top- and bottom-performing products/items/dishes with revenue, profit, margin, and units.",
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Max number of products to return (default 10)"},
            },
        },
    },
    {
        "name": "get_sales_trends",
        "description": "Get time-series revenue/profit/expense trends by day, week, or month.",
        "parameters": {
            "type": "object",
            "properties": {
                "granularity": {"type": "string", "enum": ["daily", "weekly", "monthly"]},
            },
        },
    },
    {
        "name": "get_customer_metrics",
        "description": "Get customer intelligence: RFM segments, repeat rate, CLV estimate, and inactive/at-risk count.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "get_inventory_status",
        "description": "Get inventory / ingredients / production resources status, stockout risks, reorder quantities, and wastage.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "generate_forecast",
        "description": "Run chronological ML forecasting models (Moving Average, ETS, ARIMA, XGBoost) and return predictions and validation metrics.",
        "parameters": {
            "type": "object",
            "properties": {
                "target_metric": {"type": "string", "enum": ["revenue", "quantity", "production"]},
                "horizon_days": {"type": "integer", "description": "Forecast horizon: 7, 30, 60, or 90 days"},
            },
        },
    },
    {
        "name": "detect_anomalies",
        "description": "Detect statistical and Isolation Forest anomalies in revenue, transactions, and expenses.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "simulate_business_scenario",
        "description": "Run a What-If scenario simulation on actual business financials.",
        "parameters": {
            "type": "object",
            "properties": {
                "price_change_pct": {"type": "number"},
                "cost_change_pct": {"type": "number"},
                "volume_change_pct": {"type": "number"},
                "expense_change_pct": {"type": "number"},
                "employee_cost_change_pct": {"type": "number"},
            },
        },
    },
    {
        "name": "generate_recommendations",
        "description": "Get prioritized, evidence-grounded business insights and actionable recommendations.",
        "parameters": {"type": "object", "properties": {}},
    },
]


def execute_analytical_tool(
    tool_name: str,
    args: Dict[str, Any],
    db: Session,
    business_id: str,
    industry: str,
) -> Dict[str, Any]:
    """Execute one of the 11 deterministic Python BI tools."""
    args = args or {}
    if tool_name == "get_business_summary":
        d = compute_dashboard_summary(db, business_id, args.get("start_date"), args.get("end_date"), granularity="monthly")
        return {
            "has_data": d.get("has_data"),
            "kpis": d.get("kpis"),
            "provenance": d.get("provenance"),
        }
    if tool_name == "get_revenue_metrics":
        d = compute_dashboard_summary(db, business_id, args.get("start_date"), args.get("end_date"), granularity="monthly")
        return {
            "revenue": d.get("kpis", {}).get("revenue"),
            "transactions": d.get("kpis", {}).get("transactions"),
            "aov": d.get("kpis", {}).get("aov"),
            "categories": d.get("category_performance", [])[:8],
            "provenance": d.get("provenance"),
        }
    if tool_name == "get_profit_metrics":
        fin = compute_financial_intelligence(db, business_id)
        return {
            "available": fin.get("available"),
            "pnl_statement": fin.get("pnl_statement"),
            "break_even": fin.get("break_even"),
            "expense_breakdown": fin.get("expense_breakdown", [])[:8],
            "provenance": fin.get("provenance"),
        }
    if tool_name == "get_top_products":
        limit = int(args.get("limit", 10) or 10)
        d = compute_dashboard_summary(db, business_id, granularity="monthly")
        prods = d.get("top_products", [])
        return {
            "top_products": prods[:limit],
            "lowest_among_top": list(reversed(prods[-3:])) if len(prods) >= 3 else [],
            "provenance": d.get("provenance"),
        }
    if tool_name == "get_sales_trends":
        gran = args.get("granularity", "monthly")
        if gran not in ("daily", "weekly", "monthly"):
            gran = "monthly"
        d = compute_dashboard_summary(db, business_id, granularity=gran)
        return {
            "granularity": gran,
            "trends": d.get("trends", [])[-18:],
            "provenance": d.get("provenance"),
        }
    if tool_name == "get_customer_metrics":
        c = compute_customer_intelligence(db, business_id)
        if not c.get("available"):
            return c
        return {
            "available": True,
            "summary": c["summary"],
            "segments": c["segments"],
            "inactive_threshold_days": c.get("inactive_threshold_days"),
            "source": c.get("source"),
        }
    if tool_name == "get_inventory_status":
        inv = compute_inventory_optimization(db, business_id, industry=industry)
        if not inv.get("available"):
            return inv
        return {
            "available": True,
            "resource_label": inv["resource_label"],
            "summary": inv["summary"],
            "stockout_items": [i for i in inv["items"] if i["status"] == "stockout_risk"][:8],
            "overstock_items": [i for i in inv["items"] if i["status"] == "overstock_risk"][:5],
            "operations_summary": inv.get("operations_summary", {}),
            "sources": inv.get("sources"),
        }
    if tool_name == "generate_forecast":
        metric = args.get("target_metric", "revenue")
        horizon = int(args.get("horizon_days", 30) or 30)
        fc = generate_business_forecast(db, business_id, target_metric=metric, horizon_days=horizon)
        if not fc.get("available"):
            return fc
        return {
            "available": True,
            "metric_label": fc["metric_label"],
            "horizon_days": fc["horizon_days"],
            "selected_model": fc["selected_model"],
            "projected_total": fc["projected_total"],
            "growth_vs_recent_pct": fc["growth_vs_recent_pct"],
            "data_sufficiency": fc["data_sufficiency"],
            "source": fc["source"],
            "limitations": fc["limitations"][:3],
        }
    if tool_name == "detect_anomalies":
        a = detect_business_anomalies(db, business_id)
        return {
            "available": a.get("available"),
            "total_anomalies": a.get("total_anomalies"),
            "high_severity_count": a.get("high_severity_count"),
            "top_anomalies": a.get("anomalies", [])[:8],
            "note": a.get("note"),
        }
    if tool_name == "simulate_business_scenario":
        return simulate_scenario(
            db,
            business_id,
            price_change_pct=float(args.get("price_change_pct", 0.0) or 0.0),
            cost_change_pct=float(args.get("cost_change_pct", 0.0) or 0.0),
            volume_change_pct=float(args.get("volume_change_pct", 0.0) or 0.0),
            expense_change_pct=float(args.get("expense_change_pct", 0.0) or 0.0),
            employee_cost_change_pct=float(args.get("employee_cost_change_pct", 0.0) or 0.0),
        )
    if tool_name == "generate_recommendations":
        ins = generate_grounded_insights(db, business_id, industry=industry)
        return {
            "has_data": ins.get("has_data"),
            "insights": ins.get("insights", [])[:6],
            "period": ins.get("period"),
        }

    return {"error": f"Unknown tool: {tool_name}"}
