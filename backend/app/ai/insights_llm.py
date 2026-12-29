from __future__ import annotations

import json
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from app.ai.provider import log_ai_usage, resolve_active_provider, run_structured_json


SYSTEM_PROMPT = """You are BizMind AI, an executive MSME Business Intelligence analyst.
You receive ONLY verified, deterministically calculated Python metrics (`calculated_facts` and `base_signals`).
STRICT RULES:
1. NEVER invent, estimate, or hallucinate any number, percentage, date, product, or customer count not present in the provided JSON.
2. Every insight must cite exact values from the input JSON in its `evidence` array.
3. Produce 3 to 6 high-impact, business-specific insights tailored to this business's industry and numbers.
4. Keep each insight crisp, actionable, and written in clear plain English for a business owner.
5. Never label statistical anomalies as fraud without evidence.
6. Set `source_signal_id` to the matching id from `base_signals` when an insight expands on one (so the UI preserves drill-down record links), or null otherwise.
Respond STRICTLY with valid JSON matching this schema:
{
  "executive_summary": "<2 sentence overview grounded strictly in the numbers>",
  "insights": [
    {
      "id": "<short slug>",
      "source_signal_id": "<matching id from base_signals or null>",
      "category": "<Revenue Trend|Product Performance|Profitability Opportunity|Expense Control|Inventory Risk|Operational Inefficiency|Customer Retention|Unusual Patterns|Growth Opportunity>",
      "title": "<concise headline citing a real figure>",
      "explanation": "<2 sentences grounded strictly in provided facts>",
      "evidence": [{"label": "<metric>", "value": "<exact value from input>"}],
      "time_period": "<date range from input>",
      "business_impact": "<concrete impact>",
      "recommended_action": "<specific practical action>",
      "priority": "<high|medium|low>",
      "confidence": "<High|Moderate-High|Statistical> — <basis>"
    }
  ]
}"""


def synthesize_insights_with_llm(
    db: Session,
    user_id: str,
    business_id: str,
    business_name: str,
    industry: str,
    currency: str,
    period: str,
    base_insights: List[Dict[str, Any]],
    kpis: Dict[str, Any],
    sources: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Generate real LLM-synthesized insights grounded strictly in Python-calculated facts.
    Returns explicit status so the UI never pretends statistical rules are LLM output.
    """
    resolved = resolve_active_provider(db, user_id)
    if not resolved:
        return {
            "ai_mode": "unconfigured",
            "ai_status": "unconfigured",
            "provider": None,
            "model": None,
            "executive_summary": None,
            "insights": base_insights,
            "ai_error": "No AI provider API key configured. Showing verified statistical findings calculated directly by Python — configure Gemini, OpenAI, or Groq in Settings to enable real AI synthesis.",
        }

    drill_map = {b["id"]: b.get("drill_down") for b in base_insights}
    source_map = {b["id"]: b.get("source") for b in base_insights}
    default_source = f"{sources[0]['filename']} · {sources[0]['sheet_name']}" if sources else "Uploaded dataset"

    payload = {
        "business_name": business_name,
        "industry": industry,
        "currency": currency,
        "period": period,
        "calculated_kpis": {
            k: {"label": v.get("label"), "value": v.get("value"), "available": v.get("available"), "sublabel": v.get("sublabel")}
            for k, v in (kpis or {}).items()
        },
        "base_signals": [
            {
                "id": b["id"],
                "category": b["category"],
                "title": b["title"],
                "explanation": b["explanation"],
                "evidence": b["evidence"],
                "priority": b["priority"],
            }
            for b in base_insights[:10]
        ],
    }

    try:
        res = run_structured_json(
            resolved=resolved,
            system_prompt=SYSTEM_PROMPT,
            user_prompt=json.dumps(payload, default=str),
            temperature=0.2,
            max_tokens=2600,
        )
        log_ai_usage(
            db=db,
            user_id=user_id,
            business_id=business_id,
            provider=resolved.provider,
            model=resolved.model,
            task_type="insights",
            latency_ms=res["latency_ms"],
            prompt_tokens=res["prompt_tokens"],
            completion_tokens=res["completion_tokens"],
            success=True,
        )
        data = res["data"] if isinstance(res["data"], dict) else {}
        llm_insights: List[Dict[str, Any]] = []
        for idx, raw in enumerate(data.get("insights", [])[:8]):
            if not isinstance(raw, dict) or not raw.get("title"):
                continue
            sig_id = raw.get("source_signal_id")
            prio = str(raw.get("priority", "medium")).lower()
            if prio not in ("high", "medium", "low"):
                prio = "medium"
            llm_insights.append({
                "id": str(raw.get("id") or f"ai-ins-{idx}"),
                "category": str(raw.get("category") or "Business Insight"),
                "title": str(raw.get("title")),
                "explanation": str(raw.get("explanation") or ""),
                "evidence": [
                    {"label": str(e.get("label", "")), "value": str(e.get("value", ""))}
                    for e in (raw.get("evidence") or [])
                    if isinstance(e, dict)
                ][:5],
                "time_period": str(raw.get("time_period") or period),
                "business_impact": str(raw.get("business_impact") or ""),
                "recommended_action": str(raw.get("recommended_action") or ""),
                "priority": prio,
                "confidence": str(raw.get("confidence") or "High — grounded in calculated metrics"),
                "source": source_map.get(sig_id) or default_source,
                "drill_down": drill_map.get(sig_id),
                "generated_by": f"{resolved.provider}:{resolved.model}",
            })

        if not llm_insights:
            raise ValueError("LLM returned empty insights list.")

        p_rank = {"high": 0, "medium": 1, "low": 2}
        llm_insights.sort(key=lambda i: p_rank.get(i["priority"], 3))

        return {
            "ai_mode": "llm_generated",
            "ai_status": "ok",
            "provider": res["provider"],
            "model": res["model"],
            "latency_ms": res["latency_ms"],
            "tokens": res["prompt_tokens"] + res["completion_tokens"],
            "executive_summary": str(data.get("executive_summary") or "").strip(),
            "insights": llm_insights,
            "ai_error": None,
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
            task_type="insights",
            latency_ms=0,
            success=False,
            error_message=err,
        )
        return {
            "ai_mode": "error",
            "ai_status": "error",
            "provider": resolved.provider,
            "model": resolved.model,
            "executive_summary": None,
            "insights": base_insights,
            "ai_error": f"AI insight synthesis failed ({resolved.provider}): {err[:220]}. Showing verified statistical findings instead.",
        }
