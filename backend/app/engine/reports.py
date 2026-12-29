from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.engine.analytics import compute_dashboard_summary
from app.engine.anomalies import detect_business_anomalies
from app.engine.customers import compute_customer_intelligence
from app.engine.financial import compute_financial_intelligence
from app.engine.forecasting import generate_business_forecast
from app.engine.insights import generate_grounded_insights
from app.engine.inventory import compute_inventory_optimization


FOREST = colors.HexColor("#0F3D2E")
EMERALD = colors.HexColor("#10B981")
LIGHT_BG = colors.HexColor("#F4F8F6")
TEXT_DARK = colors.HexColor("#1E293B")


def _styled_table(data: List[List[Any]], col_widths=None) -> Table:
    t = Table(data, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), FOREST),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("TEXTCOLOR", (0, 1), (-1, -1), TEXT_DARK),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def generate_pdf_report(
    db: Session,
    business_name: str,
    business_id: str,
    industry: str,
    is_synthetic: bool,
    sections: List[str],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, topMargin=0.6 * inch, bottomMargin=0.6 * inch, leftMargin=0.6 * inch, rightMargin=0.6 * inch)
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle("BizTitle", parent=styles["Title"], textColor=FOREST, fontSize=20, spaceAfter=4)
    h2_style = ParagraphStyle("BizH2", parent=styles["Heading2"], textColor=FOREST, fontSize=13, spaceBefore=14, spaceAfter=6)
    body_style = ParagraphStyle("BizBody", parent=styles["Normal"], textColor=TEXT_DARK, fontSize=9, leading=13)
    muted_style = ParagraphStyle("BizMuted", parent=styles["Normal"], textColor=colors.HexColor("#64748B"), fontSize=8, spaceAfter=8)

    story: List[Any] = []
    story.append(Paragraph(f"BizMind AI — Business Intelligence Report", title_style))
    meta = f"Business: <b>{business_name}</b> | Industry: {industry.title()} | Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
    if start_date or end_date:
        meta += f" | Filter: {start_date or 'Start'} to {end_date or 'End'}"
    if is_synthetic:
        meta += " | <b>[SYNTHETIC DEMO DATA]</b>"
    story.append(Paragraph(meta, muted_style))
    story.append(Spacer(1, 8))

    dash = compute_dashboard_summary(db, business_id, start_date=start_date, end_date=end_date, granularity="monthly")

    if "overview" in sections:
        story.append(Paragraph("1. KPI Summary", h2_style))
        rows = [["Metric", "Value", "Status / Notes"]]
        for _, k in dash.get("kpis", {}).items():
            val = f"{k['value']:,.2f}" if (k.get("available") and isinstance(k.get("value"), (int, float))) else "N/A"
            note = k.get("sublabel") or k.get("methodology") or k.get("reason") or "Calculated from uploaded data"
            rows.append([k.get("label", ""), val, str(note)[:70]])
        if len(rows) > 1:
            story.append(_styled_table(rows, col_widths=[2.0 * inch, 1.4 * inch, 3.8 * inch]))

    if "sales" in sections and dash.get("top_products"):
        story.append(Paragraph("2. Top Performing Products / Items", h2_style))
        rows = [["Product", "Revenue", "Gross Profit", "Margin %", "Units"]]
        for p in dash["top_products"][:10]:
            rows.append([
                str(p["product"])[:36],
                f"{p['revenue']:,.2f}",
                f"{p['gross_profit']:,.2f}" if p.get("gross_profit") is not None else "N/A",
                f"{p['margin_pct']:.1f}%" if p.get("margin_pct") is not None else "N/A",
                f"{p['quantity']:,.0f}" if p.get("quantity") is not None else "N/A",
            ])
        story.append(_styled_table(rows, col_widths=[2.5 * inch, 1.3 * inch, 1.3 * inch, 1.0 * inch, 1.1 * inch]))

    if "finance" in sections:
        fin = compute_financial_intelligence(db, business_id)
        if fin.get("available"):
            story.append(Paragraph("3. Financial Performance (P&L Separation)", h2_style))
            pnl = fin["pnl_statement"]
            rows = [
                ["Line Item", "Amount", "Margin / Ratio"],
                ["Revenue", f"{pnl['revenue']:,.2f}" if pnl.get("revenue") is not None else "N/A", "100.0%"],
                ["Cost of Goods Sold (COGS)", f"{pnl['cogs']:,.2f}" if pnl.get("cogs") is not None else "N/A", "—"],
                ["Gross Profit", f"{pnl['gross_profit']:,.2f}" if pnl.get("gross_profit") is not None else "N/A", f"{pnl['gross_margin_pct']:.1f}%" if pnl.get("gross_margin_pct") is not None else "N/A"],
                ["Operating Expenses", f"{pnl['operating_expenses']:,.2f}" if pnl.get("operating_expenses") is not None else "N/A", f"{pnl['opex_ratio_pct']:.1f}%" if pnl.get("opex_ratio_pct") is not None else "N/A"],
                ["Net Profit", f"{pnl['net_profit']:,.2f}" if pnl.get("net_profit") is not None else "N/A", f"{pnl['net_margin_pct']:.1f}%" if pnl.get("net_margin_pct") is not None else "N/A"],
            ]
            story.append(_styled_table(rows, col_widths=[2.6 * inch, 2.2 * inch, 2.4 * inch]))

    if "forecast" in sections:
        fc = generate_business_forecast(db, business_id, target_metric="revenue", horizon_days=30)
        story.append(Paragraph("4. 30-Day Revenue Forecast", h2_style))
        if fc.get("available"):
            sm = fc["selected_model"]
            story.append(Paragraph(
                f"Best model (chronological hold-out validation): <b>{sm['name']}</b> | RMSE: {sm['rmse']:,.2f} | WAPE: {sm['wape_pct']}% | Projected 30d Total: <b>{fc['projected_total']:,.2f}</b>. <i>Forecasts are probabilistic estimates, not guarantees.</i>",
                body_style,
            ))
        else:
            story.append(Paragraph(fc.get("reason", "Forecast unavailable."), body_style))

    if "customers" in sections:
        cust = compute_customer_intelligence(db, business_id)
        if cust.get("available"):
            story.append(Paragraph("5. Customer Segmentation Summary", h2_style))
            rows = [["Segment", "Customers", "Revenue", "Rev Share", "Avg Freq"]]
            for s in cust["segments"]:
                rows.append([s["segment"], str(s["customers"]), f"{s['revenue']:,.2f}", f"{s['revenue_share_pct']}%", str(s["avg_frequency"])])
            story.append(_styled_table(rows, col_widths=[2.0 * inch, 1.2 * inch, 1.6 * inch, 1.2 * inch, 1.2 * inch]))

    if "inventory" in sections:
        inv = compute_inventory_optimization(db, business_id, industry=industry)
        if inv.get("available") and inv.get("items"):
            story.append(Paragraph("6. Inventory & Resource Status (Top Priority Items)", h2_style))
            rows = [["Item", "Stock", "ROP", "Days Left", "Suggested Qty", "Status"]]
            for it in inv["items"][:12]:
                rows.append([
                    str(it["item"])[:28],
                    str(it["current_stock"]),
                    str(it["reorder_point"]),
                    str(it["days_of_stock_remaining"]) if it["days_of_stock_remaining"] is not None else "N/A",
                    str(it["suggested_order_qty"]),
                    it["status"].replace("_", " ").title(),
                ])
            story.append(_styled_table(rows, col_widths=[2.1 * inch, 0.9 * inch, 0.9 * inch, 0.9 * inch, 1.1 * inch, 1.3 * inch]))

    if "anomalies" in sections:
        anom = detect_business_anomalies(db, business_id)
        if anom.get("anomalies"):
            story.append(Paragraph("7. Statistical Anomalies", h2_style))
            rows = [["Date", "Metric", "Observed", "Expected Range", "Severity"]]
            for a in anom["anomalies"][:10]:
                rows.append([a["date"], a["metric"][:32], f"{a['observed_value']:,.2f}", a["expected_range"], a["severity"].title()])
            story.append(_styled_table(rows, col_widths=[1.0 * inch, 2.5 * inch, 1.1 * inch, 1.7 * inch, 0.9 * inch]))

    if "insights" in sections:
        ins = generate_grounded_insights(db, business_id, industry=industry)
        if ins.get("insights"):
            story.append(Paragraph("8. Evidence-Grounded Recommendations", h2_style))
            for item in ins["insights"][:8]:
                story.append(Paragraph(
                    f"<b>[{item['priority'].upper()}] {item['title']}</b><br/>"
                    f"{item['explanation']} <i>Action:</i> {item['recommended_action']}",
                    body_style,
                ))
                story.append(Spacer(1, 5))

    doc.build(story)
    return buf.getvalue()


def generate_excel_report(
    db: Session,
    business_name: str,
    business_id: str,
    industry: str,
    sections: List[str],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        dash = compute_dashboard_summary(db, business_id, start_date=start_date, end_date=end_date, granularity="monthly")

        if "overview" in sections:
            kpi_rows = [
                {
                    "Metric": k.get("label", key),
                    "Value": k.get("value"),
                    "Available": k.get("available"),
                    "Notes": k.get("sublabel") or k.get("methodology") or k.get("reason", ""),
                }
                for key, k in dash.get("kpis", {}).items()
            ]
            pd.DataFrame(kpi_rows).to_excel(writer, sheet_name="KPI_Summary", index=False)

        if "sales" in sections:
            if dash.get("trends"):
                pd.DataFrame(dash["trends"]).to_excel(writer, sheet_name="Sales_Trends", index=False)
            if dash.get("top_products"):
                pd.DataFrame(dash["top_products"]).to_excel(writer, sheet_name="Top_Products", index=False)
            if dash.get("category_performance"):
                pd.DataFrame(dash["category_performance"]).to_excel(writer, sheet_name="Categories", index=False)

        if "finance" in sections:
            fin = compute_financial_intelligence(db, business_id)
            if fin.get("available"):
                pnl_df = pd.DataFrame([{"Line_Item": k, "Value": v} for k, v in fin["pnl_statement"].items()])
                pnl_df.to_excel(writer, sheet_name="Financial_PnL", index=False)
                if fin.get("expense_breakdown"):
                    pd.DataFrame(fin["expense_breakdown"]).to_excel(writer, sheet_name="Expenses", index=False)

        if "forecast" in sections:
            fc = generate_business_forecast(db, business_id, target_metric="revenue", horizon_days=30)
            if fc.get("available"):
                pd.DataFrame(fc["forecast"]).to_excel(writer, sheet_name="Forecast_30d", index=False)
                pd.DataFrame(fc["models_evaluated"]).to_excel(writer, sheet_name="Forecast_Models", index=False)

        if "customers" in sections:
            cust = compute_customer_intelligence(db, business_id)
            if cust.get("available"):
                pd.DataFrame(cust["segments"]).to_excel(writer, sheet_name="Customer_Segments", index=False)
                pd.DataFrame(cust["customers"]).to_excel(writer, sheet_name="Customers_Anon", index=False)

        if "inventory" in sections:
            inv = compute_inventory_optimization(db, business_id, industry=industry)
            if inv.get("available") and inv.get("items"):
                pd.DataFrame(inv["items"]).to_excel(writer, sheet_name="Inventory", index=False)

        if "anomalies" in sections:
            anom = detect_business_anomalies(db, business_id)
            if anom.get("anomalies"):
                pd.DataFrame(anom["anomalies"]).to_excel(writer, sheet_name="Anomalies", index=False)

        if "insights" in sections:
            ins = generate_grounded_insights(db, business_id, industry=industry)
            if ins.get("insights"):
                rows = [
                    {
                        "Priority": i["priority"],
                        "Category": i["category"],
                        "Title": i["title"],
                        "Explanation": i["explanation"],
                        "Impact": i["business_impact"],
                        "Recommended_Action": i["recommended_action"],
                        "Time_Period": i["time_period"],
                        "Confidence": i["confidence"],
                        "Source": i["source"],
                    }
                    for i in ins["insights"]
                ]
                pd.DataFrame(rows).to_excel(writer, sheet_name="Insights", index=False)

    return buf.getvalue()
