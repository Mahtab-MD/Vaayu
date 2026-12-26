"""Env-driven LLM provider fallback chain with tool calling.

NO provider names or model names are hardcoded here. Everything is read from .env:
    LLM_CHAIN=p1,p2,p3
    LLM_P1_NAME=my-primary
    LLM_P1_TYPE=gemini            # or openai_compat
    LLM_P1_API_KEY=...
    LLM_P1_MODEL=...
    LLM_P1_BASE_URL=...           # required for openai_compat
    LLM_P1_THINKING_LEVEL=minimal # optional (gemini only)
"""

import json
import os
import re
import time
from typing import Callable

import httpx

from tools import TOOL_SCHEMAS, execute_tool

USER_AGENT = "AgentronTemplate/1.0"
MAX_TOOL_ROUNDS = 3


class ProviderError(Exception):
    """Single provider attempt failed (HTTP 429, 5xx, timeout, format error)."""


class AllProvidersFailedError(Exception):
    """Every provider in LLM_CHAIN failed."""


def load_chain_from_env() -> list[dict]:
    """Read ordered list of provider configs from environment variables."""
    raw = os.getenv("LLM_CHAIN", "").strip()
    if not raw:
        return []
    slots = [s.strip() for s in raw.split(",") if s.strip()]
    chain = []
    for slot in slots:
        prefix = f"LLM_{slot.upper()}_"
        ptype = os.getenv(prefix + "TYPE", "").strip().lower()
        api_key = os.getenv(prefix + "API_KEY", "").strip()
        model = os.getenv(prefix + "MODEL", "").strip()
        base_url = os.getenv(prefix + "BASE_URL", "").strip().rstrip("/")
        thinking = os.getenv(prefix + "THINKING_LEVEL", "").strip().lower()
        name = os.getenv(prefix + "NAME", "").strip() or f"{slot}:{model or ptype}"
        if not (ptype and api_key and model):
            continue
        if ptype == "openai_compat" and not base_url:
            continue
        chain.append({
            "slot": slot,
            "name": name,
            "type": ptype,
            "api_key": api_key,
            "model": model,
            "base_url": base_url,
            "thinking_level": thinking,
        })
    return chain


def split_sentences(text: str) -> list[str]:
    """Split a short reply into spoken sentences (supports '.', '!', '?', and Indic '।')."""
    cleaned = " ".join((text or "").replace("*", "").split())
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?।])\s+", cleaned)
    return [p.strip() for p in parts if p.strip()]


def _openai_tools() -> list[dict]:
    return [{"type": "function", "function": s} for s in TOOL_SCHEMAS]


def _gemini_tools() -> list[dict]:
    def _upper_types(node):
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                out[k] = v.upper() if k == "type" and isinstance(v, str) else _upper_types(v)
            return out
        if isinstance(node, list):
            return [_upper_types(x) for x in node]
        return node

    decls = [
        {
            "name": s["name"],
            "description": s["description"],
            "parameters": _upper_types(s["parameters"]),
        }
        for s in TOOL_SCHEMAS
    ]
    return [{"functionDeclarations": decls}]


def _call_openai_compat(cfg: dict, system_prompt: str, history: list[dict], timeout: float) -> tuple[str, list[dict], float]:
    """Run one turn (with up to MAX_TOOL_ROUNDS tool calls) against an OpenAI-compatible API."""
    url = cfg["base_url"]
    if not url.endswith("/chat/completions"):
        url = f"{url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {cfg['api_key']}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    messages = [{"role": "system", "content": system_prompt}] + [dict(m) for m in history]
    executed: list[dict] = []
    first_token_ms: float | None = None
    t_start = time.perf_counter()

    with httpx.Client(timeout=timeout) as client:
        for round_idx in range(MAX_TOOL_ROUNDS + 1):
            payload: dict = {
                "model": cfg["model"],
                "messages": messages,
                "temperature": 0.3,
                "max_tokens": 200,
            }
            if round_idx < MAX_TOOL_ROUNDS:
                payload["tools"] = _openai_tools()
                payload["tool_choice"] = "auto"

            try:
                resp = client.post(url, headers=headers, json=payload)
            except httpx.TimeoutException as exc:
                raise ProviderError(f"timeout after {timeout:.0f}s") from exc
            except httpx.HTTPError as exc:
                raise ProviderError(f"network error: {type(exc).__name__}") from exc

            if first_token_ms is None:
                first_token_ms = (time.perf_counter() - t_start) * 1000

            if resp.status_code != 200:
                raise ProviderError(f"HTTP {resp.status_code}")

            try:
                msg = resp.json()["choices"][0]["message"]
            except (KeyError, IndexError, ValueError) as exc:
                raise ProviderError("unexpected JSON format") from exc

            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                reply = (msg.get("content") or "").strip()
                return reply, executed, first_token_ms

            messages.append({
                "role": "assistant",
                "content": msg.get("content") or "",
                "tool_calls": tool_calls,
            })
            for tc in tool_calls:
                fn = tc.get("function", {})
                fn_name = fn.get("name", "")
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = execute_tool(fn_name, args)
                executed.append({"tool_name": fn_name, "arguments": args, "result": result})
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", fn_name),
                    "name": fn_name,
                    "content": json.dumps(result, ensure_ascii=False),
                })

    return "Done.", executed, (first_token_ms or 0.0)


def _call_gemini(cfg: dict, system_prompt: str, history: list[dict], timeout: float) -> tuple[str, list[dict], float]:
    """Run one turn (with up to MAX_TOOL_ROUNDS tool calls) against the Gemini REST API."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{cfg['model']}:generateContent"
    headers = {
        "x-goog-api-key": cfg["api_key"],
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in history
        if m.get("role") in ("user", "assistant") and m.get("content")
    ]
    gen_cfg: dict = {"temperature": 0.3, "maxOutputTokens": 256}
    if cfg.get("thinking_level"):
        gen_cfg["thinkingConfig"] = {"thinkingLevel": cfg["thinking_level"]}

    executed: list[dict] = []
    first_token_ms: float | None = None
    t_start = time.perf_counter()

    with httpx.Client(timeout=timeout) as client:
        for round_idx in range(MAX_TOOL_ROUNDS + 1):
            payload: dict = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": contents,
                "generationConfig": gen_cfg,
            }
            if round_idx < MAX_TOOL_ROUNDS:
                payload["tools"] = _gemini_tools()

            try:
                resp = client.post(url, headers=headers, json=payload)
            except httpx.TimeoutException as exc:
                raise ProviderError(f"timeout after {timeout:.0f}s") from exc
            except httpx.HTTPError as exc:
                raise ProviderError(f"network error: {type(exc).__name__}") from exc

            if first_token_ms is None:
                first_token_ms = (time.perf_counter() - t_start) * 1000

            if resp.status_code != 200:
                raise ProviderError(f"HTTP {resp.status_code}")

            try:
                data = resp.json()
                parts = data["candidates"][0]["content"]["parts"]
            except (KeyError, IndexError, ValueError) as exc:
                raise ProviderError("unexpected JSON format") from exc

            fcs = [p["functionCall"] for p in parts if "functionCall" in p]
            if not fcs:
                text = " ".join(p.get("text", "") for p in parts if "text" in p).strip()
                return text, executed, first_token_ms

            contents.append({"role": "model", "parts": parts})
            response_parts = []
            for fc in fcs:
                fn_name = fc.get("name", "")
                args = fc.get("args") or {}
                result = execute_tool(fn_name, args)
                executed.append({"tool_name": fn_name, "arguments": args, "result": result})
                response_parts.append({
                    "functionResponse": {"name": fn_name, "response": {"result": result}}
                })
            contents.append({"role": "user", "parts": response_parts})

    return "Done.", executed, (first_token_ms or 0.0)


def run_with_fallback(
    system_prompt: str,
    history: list[dict],
    chain: list[dict] | None = None,
    timeout: float | None = None,
    provider_runner: Callable | None = None,
) -> dict:
    """Try each provider in order; on HTTP 429, 5xx, timeout, or error, try the next.

    Returns dict: {reply_text, tool_calls, provider_used, llm_first_token_ms, fallback_errors}
    """
    providers = chain if chain is not None else load_chain_from_env()
    if not providers:
        raise AllProvidersFailedError("No LLM providers configured. Check LLM_CHAIN and LLM_* vars in .env.")

    req_timeout = timeout if timeout is not None else float(os.getenv("LLM_TIMEOUT_SECONDS", "20"))
    errors: list[str] = []

    for cfg in providers:
        label = f"{cfg['name']} ({cfg['model']})"
        try:
            if provider_runner is not None:
                reply, tool_calls, first_ms = provider_runner(cfg, system_prompt, history, req_timeout)
            elif cfg["type"] == "gemini":
                reply, tool_calls, first_ms = _call_gemini(cfg, system_prompt, history, req_timeout)
            elif cfg["type"] == "openai_compat":
                reply, tool_calls, first_ms = _call_openai_compat(cfg, system_prompt, history, req_timeout)
            else:
                raise ProviderError(f"unsupported type '{cfg['type']}'")

            print(f"[LLM] answered by {label} in {first_ms:.0f} ms (tools={len(tool_calls)})")
            return {
                "reply_text": (reply or "Done.").strip(),
                "tool_calls": tool_calls,
                "provider_used": label,
                "llm_first_token_ms": round(first_ms, 1),
                "fallback_errors": errors,
            }
        except ProviderError as exc:
            msg = f"{label}: {exc}"
            errors.append(msg)
            print(f"[LLM fallback] {msg} -> trying next provider")

    raise AllProvidersFailedError("All LLM providers failed: " + " | ".join(errors))
