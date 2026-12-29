from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.ai.provider import (
    _strip_json_fences,
    log_ai_usage,
    resolve_active_provider,
    run_chat_with_tools,
)
from app.ai.tools import TOOL_SCHEMAS, execute_analytical_tool
from app.models import Business


SYSTEM_PROMPT = """You are BizMind AI, an expert Business Intelligence advisor for MSME business owners.
STRICT RULES:
1. NEVER invent, guess, or fabricate financial figures, percentages, dates, product names, or counts.
2. ALWAYS call the provided analytical tools to retrieve actual calculated metrics before answering.
3. Explain findings clearly in simple, practical English with supporting numerical evidence, data source, and date range.
4. Separate Revenue, COGS, Gross Profit, Operating Expenses, and Net Profit accurately.
5. Clearly distinguish forecasts/scenarios from historical actuals and mention uncertainty where relevant.
6. Never label statistical anomalies as fraud without evidence.
7. If required data is missing (e.g. no expenses or no customer ID), explicitly state what is missing and what file/column to upload.
8. When you finish gathering tool results, respond with a STRICT JSON object (no markdown fences) matching this exact structure:
{
  "summary": "<clear natural-language answer explaining findings in plain English, citing exact figures>",
  "evidence": [{"label": "<metric name>", "value": "<exact calculated value>"}],
  "recommendations": ["<practical action item 1>", "<practical action item 2>"]
}"""


def _unconfigured_or_error_response(
    reason_status: str,  # "unconfigured" | "error"
    provider_name: Optional[str],
    error_detail: Optional[str],
    db: Session,
    business: Business,
) -> Dict[str, Any]:
    """
    Never pretend a real AI API ran when the API key is missing or the call failed.
    Returns an accurate connection status and setup/troubleshooting guidance.
    """
    if reason_status == "unconfigured":
        msg = (
            "### AI Provider Not Configured\n"
            "No valid AI API key is currently configured for Gemini, OpenAI, or Groq.\n\n"
            "- Open **Settings → AI Providers** to add an API key and run a live connection test.\n"
            "- All deterministic analytics pages (Dashboard, Forecasting, Anomalies, Customers, Inventory, Financials, Simulator, Reports) continue to work directly from Python calculations."
        )
    else:
        msg = (
            f"### AI Provider Connection Error ({provider_name or 'unknown'})\n"
            f"The live AI API call could not be completed: `{error_detail or 'Unknown error'}`\n\n"
            "- Check your API key, quota, and selected model in **Settings → AI Providers**, then click **Test Connection**.\n"
            "- No mock or simulated AI response was generated."
        )

    prov = execute_analytical_tool(
        "get_business_summary", {}, db, business.id, business.detected_industry or business.industry
    ).get("provenance", {})

    return {
        "answer": msg,
        "structured": {
            "summary": msg,
            "evidence": [],
            "recommendations": [],
        },
        "mode": reason_status,  # "unconfigured" | "error"
        "ai_status": reason_status,
        "provider": provider_name,
        "model": None,
        "tool_calls": [],
        "sources": prov.get("sources", []),
        "date_range": prov.get("date_range"),
        "latency_ms": 0,
        "tokens": 0,
        "provider_error": error_detail,
    }


def _parse_structured_reply(raw_text: str) -> Dict[str, Any]:
    """Parse structured JSON reply from the LLM; gracefully wrap plain text if model deviated."""
    cleaned = _strip_json_fences(raw_text)
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict) and isinstance(obj.get("summary"), str):
            evidence = [
                {"label": str(e.get("label", "")), "value": str(e.get("value", ""))}
                for e in (obj.get("evidence") or [])
                if isinstance(e, dict) and e.get("label")
            ]
            recs = [str(r).strip() for r in (obj.get("recommendations") or []) if str(r).strip()]
            return {
                "summary": obj["summary"].strip(),
                "evidence": evidence[:8],
                "recommendations": recs[:5],
            }
    except Exception:
        pass
    return {
        "summary": (raw_text or "").strip(),
        "evidence": [],
        "recommendations": [],
    }


def answer_business_question(
    db: Session,
    user_id: str,
    business: Business,
    question: str,
    history: List[Dict[str, str]],
) -> Dict[str, Any]:
    resolved = resolve_active_provider(db, user_id)
    if not resolved:
        return _unconfigured_or_error_response("unconfigured", None, None, db, business)

    industry = business.detected_industry or business.industry or "other"
    biz_context = (
        f"\nActive Business: {business.name} | Industry: {industry} | Currency: {business.currency}"
        + (" | NOTE: This business uses SYNTHETIC DEMO DATA." if business.is_synthetic_demo else "")
    )

    try:
        def _exec(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
            return execute_analytical_tool(name, args, db, business.id, industry)

        result = run_chat_with_tools(
            resolved=resolved,
            system_prompt=SYSTEM_PROMPT + biz_context,
            history=history,
            user_message=question,
            tool_schemas=TOOL_SCHEMAS,
            tool_executor=_exec,
        )
        log_ai_usage(
            db=db,
            user_id=user_id,
            business_id=business.id,
            provider=resolved.provider,
            model=resolved.model,
            task_type="chat",
            latency_ms=result["latency_ms"],
            prompt_tokens=result["prompt_tokens"],
            completion_tokens=result["completion_tokens"],
            success=True,
        )

        structured = _parse_structured_reply(result["text"])
        # Compose crisp readable markdown answer as well as structured object
        lines = [structured["summary"]]
        if structured["recommendations"]:
            lines.append("\n### Recommended Actions")
            for rec in structured["recommendations"]:
                lines.append(f"- {rec}")

        prov = execute_analytical_tool("get_business_summary", {}, db, business.id, industry).get("provenance", {})
        return {
            "answer": "\n".join(lines),
            "structured": structured,
            "mode": "llm_tool_calling",
            "ai_status": "ok",
            "provider": result["provider"],
            "model": result["model"],
            "tool_calls": result["tool_calls"],
            "sources": prov.get("sources", []),
            "date_range": prov.get("date_range"),
            "latency_ms": result["latency_ms"],
            "tokens": result["prompt_tokens"] + result["completion_tokens"],
            "provider_error": None,
        }
    except Exception as exc:
        err_msg = str(exc)
        if resolved.api_key and resolved.api_key in err_msg:
            err_msg = err_msg.replace(resolved.api_key, "[REDACTED]")
        log_ai_usage(
            db=db,
            user_id=user_id,
            business_id=business.id,
            provider=resolved.provider,
            model=resolved.model,
            task_type="chat",
            latency_ms=0,
            success=False,
            error_message=err_msg,
        )
        return _unconfigured_or_error_response("error", resolved.provider, err_msg[:260], db, business)


def get_suggested_questions(business: Business, available_modules: List[Dict[str, Any]]) -> List[str]:
    avail = {m["key"] for m in available_modules if m.get("available")}
    qs = [
        "Summarize my business performance and top 3 priorities.",
        "Which products or items generate the most revenue and profit?",
    ]
    if "finance" in avail:
        qs.append("Show my full P&L breakdown, margins, and break-even point.")
    if "forecasting" in avail:
        qs.append("Predict my revenue for the next 30 days and explain confidence.")
    if "customers" in avail:
        qs.append("Which customers are inactive or at risk of churning?")
    if "inventory" in avail:
        qs.append("What stock or resource risks should I address this week?")
    if "anomalies" in avail:
        qs.append("Are there any unusual revenue drops or expense spikes?")
    return qs[:6]
