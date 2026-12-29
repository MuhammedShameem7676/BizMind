from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.engine.reports import generate_excel_report, generate_pdf_report
from app.models import User
from app.security import get_current_user, get_owned_business

router = APIRouter(prefix="/businesses/{business_id}/reports", tags=["Reports"])

ALL_SECTIONS = ["overview", "sales", "finance", "forecast", "customers", "inventory", "anomalies", "insights"]


@router.get("/pdf")
def download_pdf(
    business_id: str,
    sections: Optional[str] = Query(None, description="Comma-separated section keys"),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = get_owned_business(business_id, user, db)
    sec_list = [s.strip() for s in sections.split(",") if s.strip()] if sections else ALL_SECTIONS
    data = generate_pdf_report(
        db=db,
        business_name=biz.name,
        business_id=biz.id,
        industry=biz.detected_industry or biz.industry or "other",
        is_synthetic=biz.is_synthetic_demo,
        sections=sec_list,
        start_date=start_date,
        end_date=end_date,
    )
    safe_name = biz.name.replace(" ", "_").replace("/", "_")
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="BizMind_{safe_name}_Report.pdf"'},
    )


@router.get("/excel")
def download_excel(
    business_id: str,
    sections: Optional[str] = Query(None, description="Comma-separated section keys"),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = get_owned_business(business_id, user, db)
    sec_list = [s.strip() for s in sections.split(",") if s.strip()] if sections else ALL_SECTIONS
    data = generate_excel_report(
        db=db,
        business_name=biz.name,
        business_id=biz.id,
        industry=biz.detected_industry or biz.industry or "other",
        sections=sec_list,
        start_date=start_date,
        end_date=end_date,
    )
    safe_name = biz.name.replace(" ", "_").replace("/", "_")
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="BizMind_{safe_name}_Report.xlsx"'},
    )
