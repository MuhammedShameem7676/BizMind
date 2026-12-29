from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AIProviderConfig, AIUsageLog
from app.security import decrypt_secret


AVAILABLE_MODELS: Dict[str, List[Dict[str, str]]] = {
    "gemini": [
        {"id": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash-Lite (Recommended)"},
        {"id": "gemini-3.5-flash", "label": "Gemini 3.5 Flash (Balanced)"},
        {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash (Latest)"},
    ],
    "openai": [
        {"id": "gpt-4o-mini", "label": "GPT-4o mini (Fast & Cost-Effective)"},
        {"id": "gpt-4o", "label": "GPT-4o (Flagship Reasoning)"},
        {"id": "gpt-4.1-mini", "label": "GPT-4.1 mini"},
    ],
    "groq": [
        {"id": "openai/gpt-oss-120b", "label": "GPT-OSS 120B (Recommended)"},
        {"id": "qwen/qwen3.8-27b", "label": "Qwen 3.8 27B"},
        {"id": "openai/gpt-oss-20b", "label": "GPT-OSS 20B (Ultra-fast)"},
    ],
}

DEFAULT_MODEL: Dict[str, str] = {
    "gemini": "gemini-3.5-flash-lite",
    "openai": "gpt-4o-mini",
    "groq": "openai/gpt-oss-120b",
}


@dataclass
class ResolvedProvider:
    provider: str
    model: str
    api_key: str
    source: str  # "user_config" | "env"


def _get_env_key(provider: str) -> str:
    s = get_settings()
    if provider == "gemini":
        return s.GEMINI_API_KEY
    if provider == "openai":
        return s.OPENAI_API_KEY
    if provider == "groq":
        return s.GROQ_API_KEY
    return ""


def resolve_active_provider(db: Session, user_id: str) -> Optional[ResolvedProvider]:
    """
    Resolve active AI provider following priority:
    1. User's active DB config (if key present or env key present)
    2. Default env provider (Gemini first when configured)
    3. Any configured env provider
    """
    configs = db.query(AIProviderConfig).filter(AIProviderConfig.user_id == user_id).all()
    cfg_map = {c.provider: c for c in configs}

    # Check user's explicitly active provider first
    for c in configs:
        if c.is_active:
            key = decrypt_secret(c.encrypted_api_key) or _get_env_key(c.provider)
            if key:
                return ResolvedProvider(
                    provider=c.provider,
                    model=c.selected_model or DEFAULT_MODEL[c.provider],
                    api_key=key,
                    source="user_config" if c.encrypted_api_key else "env",
                )

    # Check env keys with Gemini prioritized
    preferred_order = [get_settings().DEFAULT_AI_PROVIDER, "gemini", "openai", "groq"]
    seen = set()
    for p in preferred_order:
        if p in seen or p not in DEFAULT_MODEL:
            continue
        seen.add(p)
        c = cfg_map.get(p)
        key = (decrypt_secret(c.encrypted_api_key) if c else "") or _get_env_key(p)
        if key:
            model = (c.selected_model if c and c.selected_model else DEFAULT_MODEL[p])
            return ResolvedProvider(
                provider=p,
                model=model,
                api_key=key,
                source="user_config" if (c and c.encrypted_api_key) else "env",
            )
    return None


def log_ai_usage(
    db: Session,
    user_id: Optional[str],
    business_id: Optional[str],
    provider: str,
    model: str,
    task_type: str,
    latency_ms: int,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    success: bool = True,
    error_message: Optional[str] = None,
) -> None:
    try:
        safe_err = (error_message or "")[:400] if error_message else None
        entry = AIUsageLog(
            user_id=user_id,
            business_id=business_id,
            provider=provider,
            model=model,
            task_type=task_type,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            latency_ms=latency_ms,
            success=success,
            error_message=safe_err,
        )
        db.add(entry)
        db.commit()
    except Exception:
        db.rollback()


def _retry_call(fn: Callable[[], Any], max_retries: int = 2) -> Any:
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            msg = str(exc).lower()
            is_transient = any(t in msg for t in ("429", "rate limit", "timeout", "503", "502", "temporarily"))
            if is_transient and attempt < max_retries:
                time.sleep(0.8 * (2 ** attempt))
                continue
            raise
    if last_exc:
        raise last_exc


def test_provider_connection(
    provider: str,
    api_key: str,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Perform a real lightweight API call to validate credentials & measure latency."""
    if not api_key or len(api_key.strip()) < 8:
        return {"ok": False, "status": "error", "error": "API key is empty or too short.", "latency_ms": 0}

    chosen_model = model or DEFAULT_MODEL.get(provider, "")
    t0 = time.perf_counter()
    try:
        if provider == "gemini":
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key.strip())
            resp = _retry_call(
                lambda: client.models.generate_content(
                    model=chosen_model,
                    contents="Reply with exactly: OK",
                    config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=16),
                )
            )
            latency_ms = int((time.perf_counter() - t0) * 1000)
            usage = getattr(resp, "usage_metadata", None)
            pt = int(getattr(usage, "prompt_token_count", 0) or 0)
            ct = int(getattr(usage, "candidates_token_count", 0) or 0)
            return {
                "ok": True,
                "status": "ok",
                "provider": provider,
                "model": chosen_model,
                "latency_ms": latency_ms,
                "prompt_tokens": pt,
                "completion_tokens": ct,
                "reply": (getattr(resp, "text", "") or "").strip()[:40],
            }

        elif provider == "openai":
            from openai import OpenAI

            client = OpenAI(api_key=api_key.strip(), timeout=20.0)
            resp = _retry_call(
                lambda: client.chat.completions.create(
                    model=chosen_model,
                    messages=[{"role": "user", "content": "Reply with exactly: OK"}],
                    max_tokens=64,
                    temperature=0.0,
                )
            )
            latency_ms = int((time.perf_counter() - t0) * 1000)
            usage = getattr(resp, "usage", None)
            return {
                "ok": True,
                "status": "ok",
                "provider": provider,
                "model": chosen_model,
                "latency_ms": latency_ms,
                "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                "reply": (resp.choices[0].message.content or "").strip()[:40],
            }

        elif provider == "groq":
            from groq import Groq

            client = Groq(api_key=api_key.strip(), timeout=20.0)
            resp = _retry_call(
                lambda: client.chat.completions.create(
                    model=chosen_model,
                    messages=[{"role": "user", "content": "Reply with exactly: OK"}],
                    max_tokens=64,
                    temperature=0.0,
                )
            )
            latency_ms = int((time.perf_counter() - t0) * 1000)
            usage = getattr(resp, "usage", None)
            return {
                "ok": True,
                "status": "ok",
                "provider": provider,
                "model": chosen_model,
                "latency_ms": latency_ms,
                "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                "reply": (resp.choices[0].message.content or "").strip()[:40],
            }
        else:
            return {"ok": False, "status": "error", "error": f"Unknown provider: {provider}", "latency_ms": 0}
    except Exception as exc:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        msg = str(exc)
        # Ensure we never echo the key in errors
        if api_key and api_key in msg:
            msg = msg.replace(api_key, "[REDACTED]")
        return {"ok": False, "status": "error", "error": msg[:320], "latency_ms": latency_ms}


def run_chat_with_tools(
    resolved: ResolvedProvider,
    system_prompt: str,
    history: List[Dict[str, str]],
    user_message: str,
    tool_schemas: List[Dict[str, Any]],
    tool_executor: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    max_tool_rounds: int = 4,
) -> Dict[str, Any]:
    """
    Execute real LLM conversation with tool/function calling across
    Gemini (google-genai), OpenAI, and Groq.
    Returns text, tool_calls_trace, token counts, and latency.
    """
    t0 = time.perf_counter()
    prompt_tokens = 0
    completion_tokens = 0
    tool_trace: List[Dict[str, Any]] = []

    if resolved.provider == "gemini":
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=resolved.api_key)
        fn_decls = [
            types.FunctionDeclaration(
                name=t["name"],
                description=t["description"],
                parameters=t["parameters"],
            )
            for t in tool_schemas
        ]
        gemini_tools = [types.Tool(function_declarations=fn_decls)]

        contents: List[Any] = []
        for m in history[-8:]:
            role = "user" if m["role"] == "user" else "model"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=m["content"])]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_message)]))

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=gemini_tools,
            temperature=0.2,
        )

        final_text = ""
        for _ in range(max_tool_rounds):
            resp = _retry_call(
                lambda: client.models.generate_content(
                    model=resolved.model,
                    contents=contents,
                    config=config,
                )
            )
            usage = getattr(resp, "usage_metadata", None)
            if usage:
                prompt_tokens += int(getattr(usage, "prompt_token_count", 0) or 0)
                completion_tokens += int(getattr(usage, "candidates_token_count", 0) or 0)

            fcalls = getattr(resp, "function_calls", None)
            if fcalls:
                contents.append(resp.candidates[0].content)
                resp_parts = []
                for fc in fcalls:
                    args = dict(fc.args) if fc.args else {}
                    result = tool_executor(fc.name, args)
                    tool_trace.append({"tool": fc.name, "args": args, "result_preview": json.dumps(result, default=str)[:400]})
                    resp_parts.append(
                        types.Part.from_function_response(
                            name=fc.name,
                            response={"result": result},
                        )
                    )
                contents.append(types.Content(role="user", parts=resp_parts))
            else:
                final_text = (getattr(resp, "text", "") or "").strip()
                break

        if not final_text:
            # Force synthesis without tools
            resp = _retry_call(
                lambda: client.models.generate_content(
                    model=resolved.model,
                    contents=contents,
                    config=types.GenerateContentConfig(system_instruction=system_prompt, temperature=0.2),
                )
            )
            final_text = (getattr(resp, "text", "") or "").strip()

        return {
            "text": final_text,
            "tool_calls": tool_trace,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "provider": resolved.provider,
            "model": resolved.model,
        }

    # OpenAI & Groq share identical chat.completions tool calling shape
    if resolved.provider == "openai":
        from openai import OpenAI
        client = OpenAI(api_key=resolved.api_key, timeout=45.0)
    else:
        from groq import Groq
        client = Groq(api_key=resolved.api_key, timeout=45.0)

    oai_tools = [
        {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["parameters"]}}
        for t in tool_schemas
    ]
    messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for m in history[-8:]:
        messages.append({"role": m["role"], "content": m["content"]})
    messages.append({"role": "user", "content": user_message})

    final_text = ""
    for _ in range(max_tool_rounds):
        resp = _retry_call(
            lambda: client.chat.completions.create(
                model=resolved.model,
                messages=messages,
                tools=oai_tools,
                tool_choice="auto",
                temperature=0.2,
            )
        )
        usage = getattr(resp, "usage", None)
        if usage:
            prompt_tokens += int(getattr(usage, "prompt_tokens", 0) or 0)
            completion_tokens += int(getattr(usage, "completion_tokens", 0) or 0)

        msg = resp.choices[0].message
        if msg.tool_calls:
            messages.append({
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in msg.tool_calls
                ],
            })
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except Exception:
                    args = {}
                result = tool_executor(tc.function.name, args)
                tool_trace.append({"tool": tc.function.name, "args": args, "result_preview": json.dumps(result, default=str)[:400]})
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, default=str),
                })
        else:
            final_text = (msg.content or "").strip()
            break

    if not final_text:
        resp = _retry_call(
            lambda: client.chat.completions.create(
                model=resolved.model,
                messages=messages,
                temperature=0.2,
            )
        )
        final_text = (resp.choices[0].message.content or "").strip()

    return {
        "text": final_text,
        "tool_calls": tool_trace,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "provider": resolved.provider,
        "model": resolved.model,
    }


def _strip_json_fences(raw: str) -> str:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    return txt


def run_structured_json(
    resolved: ResolvedProvider,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.1,
    max_tokens: int = 2500,
) -> Dict[str, Any]:
    """
    Call the active LLM provider (Gemini / OpenAI / Groq) and return parsed JSON
    along with real token usage and latency metadata. Raises on API or parse errors.
    """
    t0 = time.perf_counter()
    prompt_tokens = 0
    completion_tokens = 0
    raw_text = ""

    if resolved.provider == "gemini":
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=resolved.api_key)
        resp = _retry_call(
            lambda: client.models.generate_content(
                model=resolved.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                    response_mime_type="application/json",
                ),
            )
        )
        usage = getattr(resp, "usage_metadata", None)
        if usage:
            prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
            completion_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
        raw_text = (getattr(resp, "text", "") or "").strip()
    else:
        if resolved.provider == "openai":
            from openai import OpenAI
            client = OpenAI(api_key=resolved.api_key, timeout=45.0)
        else:
            from groq import Groq
            client = Groq(api_key=resolved.api_key, timeout=45.0)

        resp = _retry_call(
            lambda: client.chat.completions.create(
                model=resolved.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
            )
        )
        usage = getattr(resp, "usage", None)
        if usage:
            prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
            completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        raw_text = (resp.choices[0].message.content or "").strip()

    parsed = json.loads(_strip_json_fences(raw_text))
    return {
        "data": parsed,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "provider": resolved.provider,
        "model": resolved.model,
    }
