from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.ai.provider import log_ai_usage, resolve_active_provider, run_structured_json
from app.engine.semantic import CANONICAL_CONCEPTS, DATASET_CATEGORIES


VALID_CONCEPTS = {c["id"] for c in CANONICAL_CONCEPTS}
VALID_CATEGORIES = set(DATASET_CATEGORIES)

SYSTEM_PROMPT = """You are a senior Business Intelligence data architect specializing in universal MSME dataset interpretation.
Given ONLY sheet metadata (column names, detected data types, null %, unique counts, and up to 3 sample values per column — never full raw datasets):
1. Classify the sheet into the most accurate business category.
2. Interpret each column into one canonical business concept from the allowed list.
3. Provide a realistic confidence score (0.0 to 1.0) and concise reasoning referencing the column name and sample pattern.
4. Provide a 1-2 sentence plain-English dataset summary explaining what business process this sheet represents and what analyses it unlocks.
5. Respect previously confirmed user mappings (`memory_matched=true`) unless clearly wrong.
Respond STRICTLY with valid JSON matching this schema:
{
  "sheet_category": "<one of allowed categories>",
  "category_confidence": 0.0,
  "dataset_summary": "<1-2 sentence interpretation>",
  "detected_industry_hint": "<retail|restaurant|textile|manufacturing|service|other>",
  "columns": [
    {
      "original_name": "<exact column name>",
      "suggested_concept": "<one of allowed concepts>",
      "confidence": 0.0,
      "reasoning": "<concise explanation>"
    }
  ]
}"""


def interpret_sheet_with_llm(
    db: Session,
    user_id: str,
    business_id: Optional[str],
    filename: str,
    sheet_name: str,
    row_count: int,
    columns_meta: List[Dict[str, Any]],
    heuristic_category: str,
) -> Dict[str, Any]:
    """
    Use the configured real LLM API (Gemini / OpenAI / Groq) to semantically interpret
    an uploaded sheet's schema and sample patterns.
    Never fabricates a successful AI response when unconfigured or failing.
    """
    resolved = resolve_active_provider(db, user_id)
    if not resolved:
        return {
            "mode": "heuristic_no_llm",
            "ai_status": "unconfigured",
            "provider": None,
            "model": None,
            "summary": None,
            "error": "No AI provider API key configured. Heuristic column matching was used; configure a key in Settings for real LLM interpretation.",
        }

    # Privacy-first: send ONLY schema metadata + max 3 short anonymized samples
    compact_cols = []
    for c in columns_meta[:45]:
        samples = [str(v)[:32] for v in (c.get("sample_values") or [])[:3]]
        # Mask email-like samples before leaving backend
        safe_samples = ["[email]" if "@" in s else s for s in samples]
        compact_cols.append({
            "original_name": c["original_name"],
            "detected_dtype": c["detected_dtype"],
            "unique_count": c["unique_count"],
            "missing_pct": c["missing_pct"],
            "sample_values": safe_samples,
            "heuristic_guess": c["suggested_concept"],
        })

    user_prompt = json.dumps(
        {
            "filename": filename,
            "sheet_name": sheet_name,
            "row_count": row_count,
            "heuristic_category": heuristic_category,
            "allowed_categories": sorted(VALID_CATEGORIES),
            "allowed_concepts": [{"id": c["id"], "label": c["label"]} for c in CANONICAL_CONCEPTS],
            "columns": compact_cols,
        },
        default=str,
    )

    try:
        res = run_structured_json(resolved, SYSTEM_PROMPT, user_prompt, temperature=0.1, max_tokens=2000)
        log_ai_usage(
            db=db,
            user_id=user_id,
            business_id=business_id,
            provider=resolved.provider,
            model=resolved.model,
            task_type="mapping",
            latency_ms=res["latency_ms"],
            prompt_tokens=res["prompt_tokens"],
            completion_tokens=res["completion_tokens"],
            success=True,
        )
        data = res["data"] if isinstance(res["data"], dict) else {}
        cat = str(data.get("sheet_category", "")).lower().strip()
        if cat not in VALID_CATEGORIES:
            cat = heuristic_category

        col_updates: Dict[str, Dict[str, Any]] = {}
        for item in data.get("columns", []):
            if not isinstance(item, dict):
                continue
            cname = str(item.get("original_name", ""))
            concept = str(item.get("suggested_concept", "other")).strip()
            if concept not in VALID_CONCEPTS:
                concept = "other"
            try:
                conf = max(0.1, min(0.99, float(item.get("confidence", 0.7))))
            except Exception:
                conf = 0.7
            col_updates[cname] = {
                "suggested_concept": concept,
                "confidence": round(conf, 2),
                "reasoning": str(item.get("reasoning", "")).strip()[:280],
            }

        return {
            "mode": "llm_semantic",
            "ai_status": "ok",
            "provider": res["provider"],
            "model": res["model"],
            "latency_ms": res["latency_ms"],
            "tokens": res["prompt_tokens"] + res["completion_tokens"],
            "sheet_category": cat,
            "category_confidence": round(max(0.1, min(0.99, float(data.get("category_confidence", 0.8)))), 2),
            "summary": str(data.get("dataset_summary", "")).strip()[:400],
            "detected_industry_hint": str(data.get("detected_industry_hint", "other")).lower().strip(),
            "column_updates": col_updates,
            "error": None,
        }
    except Exception as exc:
        err = str(exc)
        if resolved.api_key and resolved.api_key in err:
            err = err.replace(resolved.api_key, "[REDACTED]")
        log_ai_usage(
            db=db,
            user_id=user_id,
            business_id=business_id,
            provider=resolved.provider,
            model=resolved.model,
            task_type="mapping",
            latency_ms=0,
            success=False,
            error_message=err,
        )
        return {
            "mode": "heuristic_llm_error",
            "ai_status": "error",
            "provider": resolved.provider,
            "model": resolved.model,
            "summary": None,
            "error": err[:280],
        }
