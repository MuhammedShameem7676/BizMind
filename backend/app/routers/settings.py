from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.ai.provider import (
    AVAILABLE_MODELS,
    DEFAULT_MODEL,
    _get_env_key,
    log_ai_usage,
    resolve_active_provider,
    test_provider_connection,
)
from app.database import get_db
from app.models import AIProviderConfig, AIUsageLog, User
from app.schemas import ProviderConfigUpdate, ProviderTestRequest
from app.security import decrypt_secret, encrypt_secret, get_current_user, mask_key

router = APIRouter(prefix="/settings/ai", tags=["AI Settings"])


@router.get("/providers")
def get_providers(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    configs = {
        c.provider: c
        for c in db.query(AIProviderConfig).filter(AIProviderConfig.user_id == user.id).all()
    }
    resolved = resolve_active_provider(db, user.id)

    providers = []
    for p in ("gemini", "openai", "groq"):
        c = configs.get(p)
        env_key = _get_env_key(p)
        db_key = decrypt_secret(c.encrypted_api_key) if c else ""
        has_key = bool(db_key or env_key)
        key_source = "user_config" if db_key else ("env" if env_key else "none")
        # Report strictly accurate connection status (never claim an untested env key is verified)
        if not has_key:
            computed_status = "unconfigured"
        elif c and c.last_status in ("ok", "error"):
            computed_status = c.last_status
        else:
            last_call = (
                db.query(AIUsageLog)
                .filter(AIUsageLog.user_id == user.id, AIUsageLog.provider == p)
                .order_by(AIUsageLog.created_at.desc())
                .first()
            )
            if last_call:
                computed_status = "ok" if last_call.success else "error"
            else:
                computed_status = "untested"

        # Never return raw API key — only masked indicator
        providers.append({
            "provider": p,
            "label": {"gemini": "Google Gemini", "openai": "OpenAI", "groq": "Groq"}[p],
            "is_primary_default": p == "gemini",
            "has_key": has_key,
            "key_source": key_source,
            "masked_key": mask_key(db_key or env_key) if has_key else "",
            "selected_model": (c.selected_model if c and c.selected_model else DEFAULT_MODEL[p]),
            "available_models": AVAILABLE_MODELS[p],
            "is_active": bool(resolved and resolved.provider == p),
            "last_status": computed_status,
            "last_error": c.last_error if c else None,
            "last_tested_at": c.last_tested_at.isoformat() if (c and c.last_tested_at) else None,
        })

    logs = (
        db.query(AIUsageLog)
        .filter(AIUsageLog.user_id == user.id)
        .order_by(AIUsageLog.created_at.desc())
        .limit(20)
        .all()
    )
    usage_summary = {
        "total_calls": len(logs),
        "total_tokens": sum(l.total_tokens for l in logs),
        "avg_latency_ms": round(sum(l.latency_ms for l in logs) / len(logs)) if logs else 0,
        "error_count": sum(1 for l in logs if not l.success),
    }

    return {
        "active_provider": resolved.provider if resolved else None,
        "active_model": resolved.model if resolved else None,
        "providers": providers,
        "usage_summary": usage_summary,
        "recent_logs": [
            {
                "id": l.id,
                "provider": l.provider,
                "model": l.model,
                "task_type": l.task_type,
                "total_tokens": l.total_tokens,
                "latency_ms": l.latency_ms,
                "success": l.success,
                "error_message": l.error_message,
                "created_at": l.created_at.isoformat(),
            }
            for l in logs
        ],
        "privacy_disclosure": (
            "API keys are encrypted at rest on the backend and NEVER returned to the browser. "
            "Full raw datasets are NEVER sent to third-party LLM providers — only aggregated summaries "
            "and specific tool results required to answer your question."
        ),
    }


@router.put("/providers")
def save_provider_config(
    payload: ProviderConfigUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cfg = (
        db.query(AIProviderConfig)
        .filter(AIProviderConfig.user_id == user.id, AIProviderConfig.provider == payload.provider)
        .first()
    )
    if not cfg:
        cfg = AIProviderConfig(
            user_id=user.id,
            provider=payload.provider,
            selected_model=payload.selected_model or DEFAULT_MODEL[payload.provider],
        )
        db.add(cfg)

    if payload.selected_model:
        valid_ids = {m["id"] for m in AVAILABLE_MODELS[payload.provider]}
        if payload.selected_model not in valid_ids:
            raise HTTPException(status_code=400, detail="Unsupported model for selected provider.")
        cfg.selected_model = payload.selected_model

    if payload.api_key is not None:
        cleaned = payload.api_key.strip()
        if cleaned == "":
            cfg.encrypted_api_key = None
            cfg.last_status = "unconfigured"
        else:
            cfg.encrypted_api_key = encrypt_secret(cleaned)
            cfg.last_status = "saved"

    if payload.set_active:
        for other in db.query(AIProviderConfig).filter(AIProviderConfig.user_id == user.id).all():
            other.is_active = False
        cfg.is_active = True

    db.commit()
    return {"ok": True, "provider": cfg.provider, "selected_model": cfg.selected_model, "is_active": cfg.is_active}


@router.post("/test")
def test_provider(
    payload: ProviderTestRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cfg = (
        db.query(AIProviderConfig)
        .filter(AIProviderConfig.user_id == user.id, AIProviderConfig.provider == payload.provider)
        .first()
    )
    key = (payload.api_key or "").strip()
    if not key and cfg:
        key = decrypt_secret(cfg.encrypted_api_key)
    if not key:
        key = _get_env_key(payload.provider)

    model = payload.model or (cfg.selected_model if cfg else DEFAULT_MODEL[payload.provider])
    res = test_provider_connection(payload.provider, key, model)

    if cfg:
        cfg.last_status = "ok" if res["ok"] else "error"
        cfg.last_error = None if res["ok"] else res.get("error")
        cfg.last_tested_at = datetime.now(timezone.utc)
        db.commit()

    log_ai_usage(
        db=db,
        user_id=user.id,
        business_id=None,
        provider=payload.provider,
        model=model,
        task_type="test",
        latency_ms=res.get("latency_ms", 0),
        prompt_tokens=res.get("prompt_tokens", 0),
        completion_tokens=res.get("completion_tokens", 0),
        success=res["ok"],
        error_message=res.get("error"),
    )
    return res
