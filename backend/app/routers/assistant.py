from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.ai.assistant import answer_business_question, get_suggested_questions
from app.ai.provider import resolve_active_provider
from app.database import get_db
from app.engine.analytics import get_primary_sales_frame, load_business_frames, normalize_sales_df
from app.engine.industry import compute_available_modules
from app.models import ChatMessage, ChatSession, User
from app.schemas import ChatRequest
from app.security import get_current_user, get_owned_business

router = APIRouter(prefix="/businesses/{business_id}/assistant", tags=["AI Assistant"])


@router.get("/status")
def assistant_status(
    business_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = get_owned_business(business_id, user, db)
    resolved = resolve_active_provider(db, user.id)
    frames = load_business_frames(db, biz.id)
    concepts = set()
    cats = set()
    for f in frames:
        concepts.update(f.concept_map.keys())
        cats.add(f.category)
    sf = get_primary_sales_frame(frames)
    distinct_dates = 0
    has_dates = False
    if sf and "date" in sf.concept_map:
        dt = normalize_sales_df(sf)["_date"].dropna()
        has_dates = len(dt) > 0
        distinct_dates = int(dt.dt.date.nunique()) if has_dates else 0

    mods = compute_available_modules(
        concepts, cats, len(sf.df) if sf else 0, has_dates, distinct_dates, biz.detected_industry or biz.industry or "other"
    )
    return {
        "llm_configured": resolved is not None,
        "provider": resolved.provider if resolved else None,
        "model": resolved.model if resolved else None,
        "disclosure": "Only aggregated metrics and tool results (never full raw spreadsheets) are sent to external AI providers.",
        "suggested_questions": get_suggested_questions(biz, mods),
    }


@router.get("/sessions")
def list_sessions(
    business_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.business_id == business_id)
        .order_by(ChatSession.updated_at.desc())
        .limit(25)
        .all()
    )
    return {
        "sessions": [
            {
                "id": s.id,
                "title": s.title,
                "message_count": len(s.messages),
                "updated_at": s.updated_at.isoformat(),
            }
            for s in sessions
        ]
    }


@router.get("/sessions/{session_id}")
def get_session(
    business_id: str,
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    s = db.query(ChatSession).filter(ChatSession.id == session_id, ChatSession.business_id == business_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    return {
        "id": s.id,
        "title": s.title,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "metadata": m.metadata_json,
                "created_at": m.created_at.isoformat(),
            }
            for m in s.messages
        ],
    }


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    business_id: str,
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    s = db.query(ChatSession).filter(ChatSession.id == session_id, ChatSession.business_id == business_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    db.delete(s)
    db.commit()
    return None


@router.post("/chat")
def chat(
    business_id: str,
    payload: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = get_owned_business(business_id, user, db)

    session = None
    if payload.session_id:
        session = (
            db.query(ChatSession)
            .filter(ChatSession.id == payload.session_id, ChatSession.business_id == biz.id)
            .first()
        )
    if not session:
        title = payload.message.strip()[:56] + ("..." if len(payload.message.strip()) > 56 else "")
        session = ChatSession(business_id=biz.id, title=title)
        db.add(session)
        db.commit()
        db.refresh(session)

    history = [{"role": m.role, "content": m.content} for m in session.messages[-10:]]

    user_msg = ChatMessage(session_id=session.id, role="user", content=payload.message.strip(), metadata_json={})
    db.add(user_msg)
    db.commit()

    result = answer_business_question(db, user.id, biz, payload.message.strip(), history)

    meta = {
        "mode": result.get("mode"),
        "ai_status": result.get("ai_status"),
        "structured": result.get("structured"),
        "provider": result.get("provider"),
        "model": result.get("model"),
        "tool_calls": result.get("tool_calls", []),
        "sources": result.get("sources", []),
        "date_range": result.get("date_range"),
        "latency_ms": result.get("latency_ms", 0),
        "tokens": result.get("tokens", 0),
        "provider_error": result.get("provider_error"),
    }
    asst_msg = ChatMessage(session_id=session.id, role="assistant", content=result["answer"], metadata_json=meta)
    db.add(asst_msg)
    db.commit()
    db.refresh(asst_msg)

    return {
        "session_id": session.id,
        "message": {
            "id": asst_msg.id,
            "role": "assistant",
            "content": asst_msg.content,
            "metadata": meta,
            "created_at": asst_msg.created_at.isoformat(),
        },
    }
