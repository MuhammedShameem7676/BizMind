from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.engine.analytics import compute_dashboard_summary
from app.engine.anomalies import detect_business_anomalies
from app.engine.cache import business_data_version, get_or_compute
from app.engine.customers import compute_customer_intelligence
from app.engine.financial import compute_financial_intelligence
from app.engine.forecasting import generate_business_forecast
from app.engine.inventory import compute_inventory_optimization
from app.models import Dataset


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return round(max(lo, min(hi, v)), 1)


def compute_business_impact_and_roadmap(
    db: Session,
    business_id: str,
    business_name: str,
    industry: str,
    currency: str = "INR",
) -> Dict[str, Any]:
    ver = business_data_version(db, business_id)
    return get_or_compute(
        ("impact", business_id, ver, industry, currency),
        lambda: _compute_business_impact_and_roadmap_uncached(db, business_id, business_name, industry, currency),
    )


def _compute_business_impact_and_roadmap_uncached(
    db: Session,
    business_id: str,
    business_name: str,
    industry: str,
    currency: str = "INR",
) -> Dict[str, Any]:
    """
    Computes:
    1. Transparent 5-Pillar Business Health Score (0-100) using ONLY supported pillars.
    2. Defensible, formula-backed Rupee/Currency Profit Opportunity levers.
    3. Prioritized 30-Day Execution Roadmap (Week 1 / Week 2 / Week 3-4) with deep links.
    4. Copy/print-ready Executive Brief grounded strictly in verified calculations.

    Zero invented figures — every opportunity includes its exact formula & conservative assumption.
    """
    dash = compute_dashboard_summary(db, business_id, granularity="monthly")
    if not dash.get("has_data"):
        return {
            "has_data": False,
            "message": "Upload a dataset to compute your Business Health Score, profit opportunities, and 30-day action plan.",
        }

    kpis = dash.get("kpis", {})
    fin = compute_financial_intelligence(db, business_id)
    inv = compute_inventory_optimization(db, business_id, industry=industry)
    cust = compute_customer_intelligence(db, business_id)
    anom = detect_business_anomalies(db, business_id)
    fc = generate_business_forecast(db, business_id, target_metric="revenue", horizon_days=30)

    # Data Readiness from real sheet scores
    datasets = db.query(Dataset).filter(Dataset.business_id == business_id).all()
    sheets = [sh for ds in datasets for sh in ds.sheets]
    avg_quality = round(sum(s.data_quality_score for s in sheets) / len(sheets), 1) if sheets else 0.0
    confirmed_ratio = (sum(1 for s in sheets if s.mapping_confirmed) / len(sheets) * 100.0) if sheets else 0.0

    # ---------- 1. TRANSPARENT 5-PILLAR BUSINESS HEALTH SCORE ----------
    pillars: List[Dict[str, Any]] = []

    # Pillar A: Profitability
    pnl = fin.get("pnl_statement") if fin.get("available") else {}
    net_margin = pnl.get("net_margin_pct")
    gross_margin = pnl.get("gross_margin_pct")
    if net_margin is not None:
        # Map net margin [-25% .. +25%] -> [15 .. 95]
        prof_score = _clamp(55.0 + float(net_margin) * 1.6, 5.0, 98.0)
        pillars.append({
            "key": "profitability",
            "label": "Profitability",
            "score": prof_score,
            "weight": 0.30,
            "available": True,
            "metric": f"{net_margin}% net margin",
            "formula": "clamp(55 + 1.6 × net_margin%, 5, 98)",
            "status": "strong" if prof_score >= 70 else ("watch" if prof_score >= 45 else "critical"),
        })
    elif gross_margin is not None:
        prof_score = _clamp(20.0 + float(gross_margin) * 1.3, 10.0, 95.0)
        pillars.append({
            "key": "profitability",
            "label": "Profitability (Gross)",
            "score": prof_score,
            "weight": 0.25,
            "available": True,
            "metric": f"{gross_margin}% gross margin",
            "formula": "clamp(20 + 1.3 × gross_margin%, 10, 95) [OpEx missing]",
            "status": "strong" if prof_score >= 70 else ("watch" if prof_score >= 45 else "critical"),
        })

    # Pillar B: Growth Momentum
    trends = dash.get("trends", [])
    if len(trends) >= 2 and trends[-2]["revenue"] > 0:
        mom_pct = (trends[-1]["revenue"] - trends[-2]["revenue"]) / trends[-2]["revenue"] * 100.0
        growth_score = _clamp(60.0 + mom_pct * 1.5, 10.0, 98.0)
        pillars.append({
            "key": "growth",
            "label": "Growth Momentum",
            "score": growth_score,
            "weight": 0.20,
            "available": True,
            "metric": f"{mom_pct:+.1f}% ({trends[-2]['period']} → {trends[-1]['period']})",
            "formula": "clamp(60 + 1.5 × MoM_revenue_change%, 10, 98)",
            "status": "strong" if growth_score >= 70 else ("watch" if growth_score >= 45 else "critical"),
        })

    # Pillar C: Inventory / Resource Efficiency
    if inv.get("available") and inv.get("summary") and inv["summary"].get("total_items", 0) > 0:
        s = inv["summary"]
        healthy_pct = s["healthy_items"] / max(s["total_items"], 1) * 100.0
        waste_pen = float(inv.get("operations_summary", {}).get("wastage_rate_pct") or 0.0) * 2.0
        inv_score = _clamp(healthy_pct - waste_pen, 10.0, 100.0)
        pillars.append({
            "key": "inventory",
            "label": "Inventory & Ops Health",
            "score": inv_score,
            "weight": 0.18,
            "available": True,
            "metric": f"{s['healthy_items']}/{s['total_items']} healthy SKUs",
            "formula": "clamp(healthy_sku_% − 2 × wastage_rate%, 10, 100)",
            "status": "strong" if inv_score >= 70 else ("watch" if inv_score >= 45 else "critical"),
        })

    # Pillar D: Customer Retention
    if cust.get("available") and cust.get("summary"):
        cs = cust["summary"]
        rep = float(cs["repeat_rate_pct"])
        inactive_pct = cs["inactive_at_risk"] / max(cs["total_customers"], 1) * 100.0
        cust_score = _clamp(rep * 0.9 + (100.0 - inactive_pct) * 0.35, 10.0, 98.0)
        pillars.append({
            "key": "retention",
            "label": "Customer Retention",
            "score": cust_score,
            "weight": 0.17,
            "available": True,
            "metric": f"{rep:.1f}% repeat · {cs['inactive_at_risk']} at-risk",
            "formula": "clamp(0.9 × repeat_rate% + 0.35 × active_customers%, 10, 98)",
            "status": "strong" if cust_score >= 70 else ("watch" if cust_score >= 45 else "critical"),
        })

    # Pillar E: Data Readiness
    data_score = _clamp(avg_quality * 0.75 + confirmed_ratio * 0.25, 0.0, 100.0)
    pillars.append({
        "key": "data_readiness",
        "label": "Data Readiness",
        "score": data_score,
        "weight": 0.15,
        "available": True,
        "metric": f"{avg_quality:.0f}% quality · {int(confirmed_ratio)}% mapped",
        "formula": "0.75 × avg_sheet_quality + 0.25 × confirmed_mapping%",
        "status": "strong" if data_score >= 80 else ("watch" if data_score >= 55 else "critical"),
    })

    total_w = sum(p["weight"] for p in pillars) or 1.0
    for p in pillars:
        p["normalized_weight_pct"] = round(p["weight"] / total_w * 100.0, 1)
    overall_score = round(sum(p["score"] * p["weight"] for p in pillars) / total_w, 1)
    score_grade = (
        "Healthy & Scaling" if overall_score >= 75
        else ("Stable — Growth Levers Available" if overall_score >= 55
              else "Action Required — Profit Leaks Detected")
    )

    # ---------- 2. QUANTIFIED PROFIT OPPORTUNITY LEVERS ----------
    opportunities: List[Dict[str, Any]] = []
    roadmap: List[Dict[str, Any]] = []

    revenue = (kpis.get("revenue") or {}).get("value") or 0.0
    aov = (kpis.get("aov") or {}).get("value") or 0.0
    exp_breakdown = fin.get("expense_breakdown", []) if fin.get("available") else []

    # Lever 1: Operating expense efficiency (10% conservative trim on top controllable expense)
    if exp_breakdown:
        top_exp = exp_breakdown[0]
        # Prefer largest non-rent category if rent is #1 so recommendations are realistic!
        controllable = [e for e in exp_breakdown if "rent" not in e["category"].lower() and "lease" not in e["category"].lower()]
        target_exp = controllable[0] if controllable else top_exp
        save_10 = round(float(target_exp["amount"]) * 0.10, 2)
        if save_10 > 0:
            opportunities.append({
                "id": "opp-expense-opt",
                "title": f"10% Efficiency on '{target_exp['category']}'",
                "category": "Cost Optimization",
                "estimated_impact": save_10,
                "impact_type": "cost_savings",
                "effort": "Medium (1–2 wks)",
                "formula": f"10% × {target_exp['amount']:,.2f} ({target_exp['category']})",
                "assumption": "Conservative 10% renegotiation, scheduling, or efficiency reduction applied directly to bottom-line profit.",
                "action_link": "/simulator?expense=-10",
                "action_label": "Simulate −10% OpEx",
            })
            roadmap.append({
                "id": "task-exp",
                "phase": "Week 1",
                "title": f"Audit & optimize '{target_exp['category']}' spend",
                "detail": f"Currently {target_exp['share_pct']:.1f}% of operating costs ({target_exp['amount']:,.2f}). Renegotiate contracts or eliminate idle spend.",
                "estimated_impact": save_10,
                "effort": "Quick Win",
                "priority": "high",
                "href": "/simulator?expense=-10",
                "cta": "Model Saving",
            })

    # Lever 2: Pricing / Margin discipline (+3% conservative price optimization on current volume)
    if revenue > 0:
        lift_3 = round(revenue * 0.03, 2)
        opportunities.append({
            "id": "opp-pricing-lift",
            "title": "3% Selective Price Optimization",
            "category": "Pricing & Margin",
            "estimated_impact": lift_3,
            "impact_type": "revenue_profit_lift",
            "effort": "Quick Win (1–2 days)",
            "formula": f"3% × {revenue:,.2f} (holding volume constant)",
            "assumption": "Assumes modest +3% adjustment on inelastic/top-performing items without volume loss. Test elasticity first.",
            "action_link": "/simulator?price=3",
            "action_label": "Simulate +3% Price",
        })
        roadmap.append({
            "id": "task-price",
            "phase": "Week 2",
            "title": "Test +3% pricing on high-margin anchor items",
            "detail": "Focus on top-selling items with strong demand rather than raising prices across the board.",
            "estimated_impact": lift_3,
            "effort": "Quick Win",
            "priority": "medium",
            "href": "/simulator?price=3",
            "cta": "Test in Simulator",
        })

    # Lever 3: Stockout Revenue Protection (from real sales-rate + lead-time gap!)
    if inv.get("available") and inv.get("items"):
        risky = [i for i in inv["items"] if i["status"] == "stockout_risk" and i.get("avg_daily_demand", 0) > 0]
        if risky:
            top_products_map = {p["product"].strip().lower(): p for p in dash.get("top_products", [])}
            protected_rev = 0.0
            for it in risky:
                p_info = top_products_map.get(it["item"].strip().lower())
                if p_info and p_info.get("quantity") and p_info["quantity"] > 0:
                    unit_price = p_info["revenue"] / p_info["quantity"]
                else:
                    unit_price = 0.0
                # Conservative 3 days of lead-time demand at risk per critical SKU
                protected_rev += it["avg_daily_demand"] * min(it["lead_time_days"], 3) * unit_price
            protected_rev = round(protected_rev, 2)
            if protected_rev > 0:
                opportunities.append({
                    "id": "opp-stockout-protect",
                    "title": f"Protect Revenue on {len(risky)} At-Risk SKU(s)",
                    "category": "Stockout Prevention",
                    "estimated_impact": protected_rev,
                    "impact_type": "protected_revenue",
                    "effort": "Quick Win (Today)",
                    "formula": f"Σ (avg_daily_demand × min(lead_time, 3d) × unit_price) across {len(risky)} critical SKU(s)",
                    "assumption": "Conservative 3-day stockout exposure estimated from realized product unit selling prices.",
                    "action_link": "/inventory",
                    "action_label": "Open Reorder Plan",
                })
                roadmap.append({
                    "id": "task-inv",
                    "phase": "Week 1",
                    "title": f"Restock {len(risky)} item(s) below Reorder At threshold",
                    "detail": f"Priority items: {', '.join(i['item'] for i in risky[:3])}. Prevents lost sales during supplier lead time.",
                    "estimated_impact": protected_rev,
                    "effort": "Quick Win",
                    "priority": "high",
                    "href": "/inventory",
                    "cta": "View Reorder List",
                })

    # Lever 4: Wastage / Scrap Reduction (Restaurant / Manufacturing)
    ops = inv.get("operations_summary", {}) if inv.get("available") else {}
    if ops.get("total_wastage") and ops["total_wastage"] > 0:
        units_saved = round(float(ops["total_wastage"]) * 0.25, 1)
        est_waste_val = 0.0
        # Estimate unit value conservatively from average COGS/unit if known
        cogs_val = pnl.get("cogs")
        units_sold_val = (kpis.get("products_sold") or {}).get("value") or ops.get("total_production_output")
        if cogs_val and units_sold_val and units_sold_val > 0:
            est_waste_val = round(units_saved * (float(cogs_val) / float(units_sold_val)), 2)
        if est_waste_val > 0:
            opportunities.append({
                "id": "opp-waste-cut",
                "title": "25% Reduction in Wastage / Scrap",
                "category": "Operational Efficiency",
                "estimated_impact": est_waste_val,
                "impact_type": "cost_savings",
                "effort": "Medium (2 wks)",
                "formula": f"25% × {ops['total_wastage']:,.1f} wasted units × avg unit cost",
                "assumption": "Uses average unit direct cost across recorded output. Focus on top-wasted items first.",
                "action_link": "/inventory",
                "action_label": "Inspect Wastage",
            })
            roadmap.append({
                "id": "task-waste",
                "phase": "Week 2",
                "title": "Cut wastage/scrap by 25% on top loss items",
                "detail": f"Saving {units_saved:,.1f} wasted units directly lowers material/food cost.",
                "estimated_impact": est_waste_val,
                "effort": "Medium",
                "priority": "high",
                "href": "/inventory",
                "cta": "See Loss Items",
            })

    # Lever 5: Inactive Customer Reactivation (15% of at-risk returning once)
    if cust.get("available") and cust.get("summary") and cust["summary"].get("inactive_at_risk", 0) > 0 and aov > 0:
        at_risk = int(cust["summary"]["inactive_at_risk"])
        reactivated = max(1, round(at_risk * 0.15))
        react_rev = round(reactivated * aov, 2)
        opportunities.append({
            "id": "opp-customer-winback",
            "title": f"Reactivate {reactivated} Inactive Customer(s) (15%)",
            "category": "Customer Retention",
            "estimated_impact": react_rev,
            "impact_type": "revenue_lift",
            "effort": "Medium (1 wk)",
            "formula": f"round(15% × {at_risk} inactive) × {aov:,.2f} AOV",
            "assumption": "Assumes 15% of inactive customers place 1 repeat order at the historical average order value.",
            "action_link": "/customers",
            "action_label": "View At-Risk Segment",
        })
        roadmap.append({
            "id": "task-cust",
            "phase": "Week 3–4",
            "title": f"Launch win-back campaign for {at_risk} inactive customer(s)",
            "detail": f"Converting just 15% ({reactivated} buyers) for 1 order recovers ~{react_rev:,.0f} in revenue.",
            "estimated_impact": react_rev,
            "effort": "Medium",
            "priority": "medium",
            "href": "/customers",
            "cta": "Open Customers",
        })

    # Always include Data Hygiene & Anomaly Audit tasks for operational rigor
    if any(s.duplicate_count > 0 or s.missing_cell_count > 0 for s in sheets):
        roadmap.append({
            "id": "task-clean",
            "phase": "Week 1",
            "title": "Run Data Cleaning & Health Check",
            "detail": f"Current average sheet quality is {avg_quality:.0f}/100. Clean duplicates/blanks on processed copies before closing month-end.",
            "estimated_impact": 0.0,
            "effort": "Quick Win",
            "priority": "low",
            "href": "/datasets",
            "cta": "Open Data & Mapping",
        })

    if anom.get("high_severity_count", 0) > 0:
        roadmap.append({
            "id": "task-anom",
            "phase": "Week 3–4",
            "title": f"Investigate {anom['high_severity_count']} high-severity statistical anomaly(ies)",
            "detail": "Verify unusual spikes/drops against invoices and operational logs (statistical outlier ≠ fraud).",
            "estimated_impact": 0.0,
            "effort": "Quick Win",
            "priority": "medium",
            "href": "/anomalies",
            "cta": "Inspect Anomalies",
        })

    opportunities.sort(key=lambda o: o["estimated_impact"], reverse=True)
    phase_order = {"Week 1": 0, "Week 2": 1, "Week 3–4": 2}
    roadmap.sort(key=lambda r: (phase_order.get(r["phase"], 9), -r["estimated_impact"]))

    total_upside = round(sum(o["estimated_impact"] for o in opportunities), 2)
    sym = "₹" if currency == "INR" else (f"{currency} ")

    # ---------- 3. COPY / PRINT-READY EXECUTIVE BRIEF ----------
    dr = dash.get("provenance", {}).get("date_range")
    period_str = f"{dr['start']} to {dr['end']}" if dr else "Full uploaded period"
    brief_lines = [
        f"# Executive Business Brief — {business_name}",
        f"**Industry:** {industry.title()} | **Period:** {period_str} | **Currency:** {currency}",
        f"**Business Health Score:** **{overall_score}/100** ({score_grade})",
        "",
        "## Verified Financial Snapshot",
        f"- **Revenue:** {sym}{(pnl.get('revenue') or 0):,.2f}",
    ]
    if pnl.get("gross_profit") is not None:
        brief_lines.append(f"- **Gross Profit:** {sym}{pnl['gross_profit']:,.2f} ({pnl.get('gross_margin_pct')}%)")
    if pnl.get("operating_expenses") is not None:
        brief_lines.append(f"- **Operating Expenses:** {sym}{pnl['operating_expenses']:,.2f}")
    if pnl.get("net_profit") is not None:
        brief_lines.append(f"- **Net Profit:** {sym}{pnl['net_profit']:,.2f} ({pnl.get('net_margin_pct')}%)")
    if fc.get("available"):
        brief_lines.append(f"- **30-Day ML Forecast ({fc['selected_model']['name']}):** {sym}{fc['projected_total']:,.2f} (Hold-out WAPE: {fc['selected_model']['wape_pct']}%)")

    brief_lines += [
        "",
        f"## Quantified Opportunity Summary (Estimated: {sym}{total_upside:,.2f})",
    ]
    for o in opportunities[:5]:
        brief_lines.append(f"- **{o['title']}**: ~{sym}{o['estimated_impact']:,.2f} — _{o['formula']}_")

    brief_lines += ["", "## 30-Day Priority Action Plan"]
    for t in roadmap[:6]:
        brief_lines.append(f"- **[{t['phase']}] {t['title']}** — {t['detail']}")

    brief_lines += [
        "",
        "_Disclaimer: Opportunities and forecasts are evidence-based estimates calculated from historical records, not guaranteed outcomes. Raw datasets remain immutable._",
    ]

    return {
        "has_data": True,
        "business_name": business_name,
        "industry": industry,
        "currency": currency,
        "period": period_str,
        "health_score": overall_score,
        "score_grade": score_grade,
        "pillars": pillars,
        "total_estimated_upside": total_upside,
        "opportunity_disclaimer": (
            "Quantified opportunities are conservative scenario estimates derived directly from your uploaded data — "
            "they are not guaranteed outcomes and should be validated with local market conditions."
        ),
        "opportunities": opportunities,
        "roadmap": roadmap,
        "executive_brief_markdown": "\n".join(brief_lines),
        "data_quality_avg": avg_quality,
        "provenance": dash.get("provenance", {}),
    }
