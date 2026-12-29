from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.engine.analytics import (
    compute_dashboard_summary,
    get_expense_frames,
    get_primary_sales_frame,
    load_business_frames,
    normalize_expense_df,
    normalize_sales_df,
)
from app.engine.cache import business_data_version, get_or_compute


def compute_financial_intelligence(db: Session, business_id: str) -> Dict[str, Any]:
    ver = business_data_version(db, business_id)
    return get_or_compute(
        ("finance", business_id, ver),
        lambda: _compute_financial_intelligence_uncached(db, business_id),
    )


def _compute_financial_intelligence_uncached(db: Session, business_id: str) -> Dict[str, Any]:
    dash = compute_dashboard_summary(db, business_id, granularity="monthly")
    if not dash.get("has_data"):
        return {
            "available": False,
            "reason": "Upload sales and/or expense datasets to unlock Financial Intelligence.",
        }

    kpis = dash["kpis"]
    revenue = (kpis.get("revenue") or {}).get("value")
    gross_profit = (kpis.get("gross_profit") or {}).get("value")
    expenses = (kpis.get("expenses") or {}).get("value")
    net_profit = (kpis.get("net_profit") or {}).get("value")
    txns = (kpis.get("transactions") or {}).get("value") or 0

    cogs = round(revenue - gross_profit, 2) if (revenue is not None and gross_profit is not None) else None
    gross_margin_pct = round(gross_profit / revenue * 100.0, 2) if (revenue and revenue > 0 and gross_profit is not None) else None
    net_margin_pct = round(net_profit / revenue * 100.0, 2) if (revenue and revenue > 0 and net_profit is not None) else None
    opex_ratio_pct = round(expenses / revenue * 100.0, 2) if (revenue and revenue > 0 and expenses is not None) else None

    # Estimate fixed vs variable operating expenses by category keywords
    frames = load_business_frames(db, business_id)
    exp_frames = get_expense_frames(frames)
    fixed_expenses = 0.0
    variable_opex = 0.0
    employee_costs = 0.0

    for ef in exp_frames:
        edf = normalize_expense_df(ef).dropna(subset=["_expense_amount"])
        for _, r in edf.iterrows():
            cat = str(r["_expense_category"]).lower()
            amt = float(r["_expense_amount"])
            if any(k in cat for k in ("salary", "salaries", "payroll", "wage", "staff", "labor", "labour")):
                employee_costs += amt
                fixed_expenses += amt
            elif any(k in cat for k in ("rent", "lease", "insurance", "software", "subscription", "depreciation", "internet", "license")):
                fixed_expenses += amt
            else:
                variable_opex += amt

    # Break-even analysis (only when both Revenue and COGS/OpEx inputs support it)
    break_even: Dict[str, Any] = {"available": False}
    if revenue and revenue > 0 and (cogs is not None) and (expenses is not None):
        contribution_margin = revenue - cogs
        cm_ratio = contribution_margin / revenue
        if cm_ratio > 0:
            be_revenue = round(expenses / cm_ratio, 2)
            aov = (revenue / txns) if txns > 0 else None
            be_orders = int(np.ceil(be_revenue / aov)) if aov and aov > 0 else None
            margin_of_safety = round((revenue - be_revenue) / revenue * 100.0, 1)
            break_even = {
                "available": True,
                "break_even_revenue": be_revenue,
                "break_even_orders": be_orders,
                "contribution_margin_pct": round(cm_ratio * 100.0, 2),
                "margin_of_safety_pct": margin_of_safety,
                "fixed_only_break_even_revenue": round(fixed_expenses / cm_ratio, 2) if fixed_expenses > 0 else None,
                "assumption": (
                    "Primary break-even treats ALL recorded Operating Expenses as fixed period costs and COGS as variable cost "
                    "(conservative upper bound). Fixed-only estimate uses rent/payroll/insurance/software categories."
                ),
            }
    elif revenue and revenue > 0 and expenses is not None:
        break_even = {
            "available": False,
            "reason": "Purchase Cost / COGS column is required to compute accurate contribution margin and break-even point.",
        }

    # Monthly P&L series
    monthly_pnl = dash.get("trends", [])

    # Expense trends
    expense_trends: List[Dict[str, Any]] = []
    if exp_frames:
        edf_all = pd.concat([normalize_expense_df(f) for f in exp_frames], ignore_index=True)
        if edf_all["_date"].notna().any():
            edf_all["_m"] = edf_all["_date"].dt.to_period("M").astype(str)
            grp = edf_all.groupby("_m")["_expense_amount"].sum().reset_index().sort_values("_m")
            expense_trends = [{"period": str(r["_m"]), "expenses": round(float(r["_expense_amount"]), 2)} for _, r in grp.iterrows()]

    return {
        "available": True,
        "data_quality_warnings": dash.get("data_quality_warnings", []),
        "provenance": dash.get("provenance", {}),
        "pnl_statement": {
            "revenue": revenue,
            "cogs": cogs,
            "gross_profit": gross_profit,
            "gross_margin_pct": gross_margin_pct,
            "operating_expenses": expenses,
            "employee_costs_detected": round(employee_costs, 2) if employee_costs > 0 else None,
            "fixed_opex_est": round(fixed_expenses, 2) if exp_frames else None,
            "variable_opex_est": round(variable_opex, 2) if exp_frames else None,
            "opex_ratio_pct": opex_ratio_pct,
            "net_profit": net_profit,
            "net_margin_pct": net_margin_pct,
            "note": "Revenue, Gross Profit, Operating Expenses, and Net Profit are tracked separately. Cash flow is not inferred unless a dedicated Cash Flow ledger is uploaded.",
        },
        "break_even": break_even,
        "expense_breakdown": dash.get("expense_breakdown", []),
        "expense_trends": expense_trends,
        "monthly_pnl": monthly_pnl,
    }


def simulate_scenario(
    db: Session,
    business_id: str,
    price_change_pct: float = 0.0,
    cost_change_pct: float = 0.0,
    volume_change_pct: float = 0.0,
    expense_change_pct: float = 0.0,
    employee_cost_change_pct: float = 0.0,
    inventory_change_pct: float = 0.0,
) -> Dict[str, Any]:
    fin = compute_financial_intelligence(db, business_id)
    if not fin.get("available"):
        return {"available": False, "reason": "No financial baseline data available to simulate scenarios."}

    pnl = fin["pnl_statement"]
    base_rev = float(pnl["revenue"] or 0.0)
    base_cogs = float(pnl["cogs"] or 0.0) if pnl["cogs"] is not None else None
    base_opex = float(pnl["operating_expenses"] or 0.0)
    base_emp = float(pnl["employee_costs_detected"] or 0.0)
    non_emp_opex = max(0.0, base_opex - base_emp)

    price_f = 1.0 + price_change_pct / 100.0
    vol_f = 1.0 + volume_change_pct / 100.0
    cost_f = 1.0 + cost_change_pct / 100.0
    exp_f = 1.0 + expense_change_pct / 100.0
    emp_f = 1.0 + employee_cost_change_pct / 100.0

    proj_rev = round(base_rev * price_f * vol_f, 2)
    proj_cogs = round(base_cogs * cost_f * vol_f, 2) if base_cogs is not None else None
    proj_non_emp_opex = non_emp_opex * exp_f
    proj_emp_cost = base_emp * emp_f
    proj_opex = round(proj_non_emp_opex + proj_emp_cost, 2)

    base_gp = round(base_rev - base_cogs, 2) if base_cogs is not None else None
    proj_gp = round(proj_rev - proj_cogs, 2) if proj_cogs is not None else None

    base_net = round((base_gp if base_gp is not None else base_rev) - base_opex, 2)
    proj_net = round((proj_gp if proj_gp is not None else proj_rev) - proj_opex, 2)

    base_margin = round(base_net / base_rev * 100.0, 2) if base_rev > 0 else 0.0
    proj_margin = round(proj_net / proj_rev * 100.0, 2) if proj_rev > 0 else 0.0

    # Inventory working capital impact note
    inv_impact_note = None
    if inventory_change_pct != 0:
        inv_impact_note = (
            f"Adjusting inventory levels by {inventory_change_pct:+.1f}% affects working capital tied up in stock and stockout buffer."
        )

    return {
        "available": True,
        "disclaimer": "Scenario projection based on your entered assumptions applied to historical actuals — NOT a guaranteed outcome.",
        "assumptions": {
            "price_change_pct": price_change_pct,
            "cost_change_pct": cost_change_pct,
            "volume_change_pct": volume_change_pct,
            "expense_change_pct": expense_change_pct,
            "employee_cost_change_pct": employee_cost_change_pct,
            "inventory_change_pct": inventory_change_pct,
        },
        "baseline": {
            "revenue": round(base_rev, 2),
            "cogs": round(base_cogs, 2) if base_cogs is not None else None,
            "gross_profit": base_gp,
            "expenses": round(base_opex, 2),
            "employee_costs": round(base_emp, 2),
            "net_profit": base_net,
            "profit_margin_pct": base_margin,
        },
        "projected": {
            "revenue": proj_rev,
            "cogs": proj_cogs,
            "gross_profit": proj_gp,
            "expenses": proj_opex,
            "employee_costs": round(proj_emp_cost, 2),
            "net_profit": proj_net,
            "profit_margin_pct": proj_margin,
        },
        "deltas": {
            "revenue_delta": round(proj_rev - base_rev, 2),
            "revenue_delta_pct": round((proj_rev - base_rev) / base_rev * 100.0, 1) if base_rev > 0 else 0.0,
            "expense_delta": round(proj_opex - base_opex, 2),
            "profit_delta": round(proj_net - base_net, 2),
            "profit_delta_pct": round((proj_net - base_net) / abs(base_net) * 100.0, 1) if base_net != 0 else 0.0,
            "margin_delta_pts": round(proj_margin - base_margin, 2),
        },
        "inventory_impact_note": inv_impact_note,
        "provenance": fin.get("provenance", {}),
    }
