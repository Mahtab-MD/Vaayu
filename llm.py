"""Env-driven LLM provider fallback chain with tool calling for Vaayu.

NO provider names or model names are hardcoded here. Everything is read from .env:
    LLM_CHAIN=p1,p2,p3
    LLM_P1_NAME=my-primary
    LLM_P1_TYPE=gemini            # or openai_compat
    LLM_P1_API_KEY=...
    LLM_P1_MODEL=...
    LLM_P1_BASE_URL=...           # required for openai_compat
    LLM_P1_THINKING_LEVEL=minimal # optional (gemini only)
"""

from __future__ import annotations

import atexit
import json
import math
import os
import re
import sys
import threading
import time
from typing import Callable

import httpx

from tools import TOOL_SCHEMAS, execute_tool

USER_AGENT = "Vaayu/2.0"
MAX_TOOL_ROUNDS = 4

_DEFAULT_HTTPX_CLIENT_CLS = httpx.Client
_HTTP_CLIENT: httpx.Client | None = None
_HTTP_LOCK = threading.Lock()


def _close_http_client() -> None:
    global _HTTP_CLIENT
    with _HTTP_LOCK:
        if _HTTP_CLIENT is not None:
            try:
                _HTTP_CLIENT.close()
            except Exception:
                pass
            _HTTP_CLIENT = None


atexit.register(_close_http_client)


def _get_pooled_client() -> httpx.Client:
    """Return a shared keep-alive httpx.Client for LLM calls."""
    global _HTTP_CLIENT
    with _HTTP_LOCK:
        if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
            _HTTP_CLIENT = _DEFAULT_HTTPX_CLIENT_CLS(
                limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
            )
        return _HTTP_CLIENT


def _post_llm(url: str, timeout: float, **kwargs) -> httpx.Response:
    if httpx.Client is not _DEFAULT_HTTPX_CLIENT_CLS:
        with httpx.Client(timeout=timeout) as client:
            return client.post(url, **kwargs)
    return _get_pooled_client().post(url, timeout=timeout, **kwargs)


def _strip_large_fields(obj):
    """Strip base64 photo thumbnails before sending tool outputs back to the LLM."""
    if isinstance(obj, dict):
        return {k: _strip_large_fields(v) for k, v in obj.items() if k != "photo_thumbnail_b64"}
    if isinstance(obj, list):
        return [_strip_large_fields(x) for x in obj]
    return obj


_INFO_OR_STATE_TOOLS = {"open_sector", "set_language", "get_relief_guidance", "prompt_photo_upload"}
_ABBREV_RE = re.compile(
    r"(?:^|\s)(?:h\.no|s\.no|e\.g|i\.e|dr|mr|mrs|ms|no|rs|st|rd|ltd)$",
    re.IGNORECASE,
)
_LIST_MARKER_RE = re.compile(r"(?:^|\s)\d$")


def _parse_timeout(raw: object = None, default: float = 7.0) -> float:
    text = os.getenv("LLM_TIMEOUT_SECONDS", str(default)).strip() if raw is None else raw
    try:
        val = float(text)  # type: ignore[arg-type]
    except (ValueError, TypeError):
        return default
    if not math.isfinite(val) or val <= 0:
        return default
    return val


def _short_circuit_reply(round_calls: list[dict]) -> str | None:
    """Skip wasted LLM Round 2 when server already has the exact spoken reply."""
    if not round_calls:
        return None
    if len(round_calls) == 1:
        tc = round_calls[0]
        fn = tc.get("tool_name")
        res = tc.get("result")
        if not isinstance(res, dict) or res.get("error") or res.get("ok") is False:
            return None
        if res.get("readback_text"):
            return str(res["readback_text"])
        if fn == "open_sector":
            if res.get("needs_disambiguation") and res.get("question"):
                return str(res["question"])
            if res.get("ok") and res.get("address_questions"):
                label = str(res.get("sector_label") or res.get("sector") or "").strip()
                q0 = str(res["address_questions"][0]).strip()
                return f"{label}. {q0}" if label else q0
        if fn == "prompt_photo_upload" and res.get("ok") and res.get("message"):
            return str(res["message"])
        return None

    # Multi-tool round: only short-circuit readback_text when no sibling error/info tool
    # (e.g. get_relief_guidance) and no subsequent state/language/info tool exists.
    for idx in range(len(round_calls) - 1, -1, -1):
        res = round_calls[idx].get("result")
        if isinstance(res, dict) and res.get("readback_text"):
            if res.get("error") or res.get("ok") is False:
                return None
            for j, other in enumerate(round_calls):
                if j == idx:
                    continue
                o_fn = other.get("tool_name")
                o_res = other.get("result")
                if not isinstance(o_res, dict) or o_res.get("error") or o_res.get("ok") is False:
                    return None
                if o_fn == "get_relief_guidance":
                    return None
                if j > idx and o_fn in _INFO_OR_STATE_TOOLS:
                    return None
            return str(res["readback_text"])
    return None


class ProviderError(Exception):
    """Single provider attempt failed (HTTP 429, 503, 5xx, timeout, format error)."""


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
        thinking_budget = os.getenv(prefix + "THINKING_BUDGET", "").strip()
        name = os.getenv(prefix + "NAME", "").strip() or f"{slot}:{model or ptype}"
        missing = []
        if not ptype:
            missing.append("TYPE")
        if not api_key:
            missing.append("API_KEY")
        if not model:
            missing.append("MODEL")
        if missing:
            print(f"[LLM config] skipping slot '{slot}': missing {', '.join(missing)}", file=sys.stderr)
            continue
        if ptype not in ("gemini", "openai_compat"):
            print(f"[LLM config] skipping slot '{slot}': unsupported TYPE '{ptype}'", file=sys.stderr)
            continue
        if ptype == "openai_compat" and not base_url:
            print(f"[LLM config] skipping slot '{slot}': missing BASE_URL for openai_compat", file=sys.stderr)
            continue
        chain.append({
            "slot": slot,
            "name": name,
            "type": ptype,
            "api_key": api_key,
            "model": model,
            "base_url": base_url,
            "thinking_level": thinking,
            "thinking_budget": thinking_budget,
        })
    return chain


def split_sentences(text: str) -> list[str]:
    """Split a reply into spoken sentences (supports '.', '!', '?', '।', and '॥').

    Avoids splitting after common abbreviations (Dr., Mr., Mrs., Ms., No., H.No.,
    S.No., Rs., St., Rd., Ltd., e.g., i.e.) or single-digit list markers (1. ).
    """
    cleaned = " ".join((text or "").replace("*", "").split())
    if not cleaned:
        return []
    sentences: list[str] = []
    start = 0
    for m in re.finditer(r"([.!?।॥]+)\s+", cleaned):
        punct = m.group(1)
        if punct == ".":
            before = cleaned[:m.start()]
            if _ABBREV_RE.search(before) or _LIST_MARKER_RE.search(before):
                continue
        seg = cleaned[start:m.end(1)].strip()
        if seg:
            sentences.append(seg)
        start = m.end()
    tail = cleaned[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


def _openai_tools() -> list[dict]:
    return [{"type": "function", "function": s} for s in TOOL_SCHEMAS]


def _gemini_tools() -> list[dict]:
    def _convert_schema(node: dict) -> dict:
        out: dict = {}
        raw_type = node.get("type")
        if isinstance(raw_type, str):
            out["type"] = raw_type.upper()
        elif isinstance(raw_type, list):
            non_null = [t for t in raw_type if isinstance(t, str) and t.lower() != "null"]
            if len(non_null) == 1:
                out["type"] = non_null[0].upper()
            if any(isinstance(t, str) and t.lower() == "null" for t in raw_type):
                out["nullable"] = True
        for k in ("description", "enum", "format", "nullable", "minimum", "maximum", "minLength", "maxLength"):
            if k in node and k not in out:
                out[k] = node[k]
        props = node.get("properties")
        if isinstance(props, dict) and props:
            out["properties"] = {
                pk: _convert_schema(pv)
                for pk, pv in props.items()
                if isinstance(pv, dict)
            }
        req = node.get("required")
        if isinstance(req, list) and req:
            out["required"] = list(req)
        items = node.get("items")
        if isinstance(items, dict):
            out["items"] = _convert_schema(items)
        return out

    decls = []
    for s in TOOL_SCHEMAS:
        decl: dict = {
            "name": s["name"],
            "description": s["description"],
        }
        params = s.get("parameters")
        if isinstance(params, dict):
            props = params.get("properties")
            if isinstance(props, dict) and props:
                decl["parameters"] = _convert_schema(params)
        decls.append(decl)
    return [{"functionDeclarations": decls}]


def _call_openai_compat(
    cfg: dict,
    system_prompt: str,
    history: list[dict],
    timeout: float,
    session_id: str = "default",
    deadline: float | None = None,
    executed_out: list[dict] | None = None,
) -> tuple[str, list[dict], float]:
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
    turn_deadline = deadline if deadline is not None else (time.monotonic() + max(timeout * 2.0, timeout))

    for round_idx in range(MAX_TOOL_ROUNDS + 1):
        remaining = turn_deadline - time.monotonic()
        if remaining <= 0.05:
            raise ProviderError("turn deadline exceeded")
        call_timeout = min(timeout, remaining)

        payload: dict = {
            "model": cfg["model"],
            "messages": messages,
            "temperature": 0.25,
            "max_tokens": 512,
        }
        if round_idx < MAX_TOOL_ROUNDS:
            payload["tools"] = _openai_tools()
            payload["tool_choice"] = "auto"

        try:
            resp = _post_llm(url, call_timeout, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"timeout after {call_timeout:.1f}s") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"network error: {type(exc).__name__}") from exc

        if first_token_ms is None:
            first_token_ms = (time.perf_counter() - t_start) * 1000

        if resp.status_code != 200:
            raise ProviderError(f"HTTP {resp.status_code}")

        try:
            body = resp.json()
            if not isinstance(body, dict):
                raise TypeError("response JSON is not an object")
            choices = body["choices"]
            if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                raise TypeError("invalid choices")
            msg = choices[0]["message"]
            if not isinstance(msg, dict):
                raise TypeError("message is not an object")
        except (KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
            raise ProviderError("unexpected JSON format") from exc

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            reply = str(msg.get("content") or "").strip()
            if not reply:
                raise ProviderError("empty reply")
            return reply, executed, first_token_ms
        if not isinstance(tool_calls, list):
            raise ProviderError("unexpected JSON format")

        if round_idx == MAX_TOOL_ROUNDS:
            print(f"[LLM] max tool rounds reached for {cfg.get('name', 'openai_compat')}; skipping remaining tool calls", file=sys.stderr)
            reply = str(msg.get("content") or "").strip()
            return reply or "Done.", executed, first_token_ms

        messages.append({
            "role": "assistant",
            "content": msg.get("content"),
            "tool_calls": tool_calls,
        })
        round_calls = []
        for idx, tc in enumerate(tool_calls):
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function")
            if not isinstance(fn, dict):
                continue
            fn_name = str(fn.get("name") or "")
            call_id = tc.get("id") or f"{fn_name}_{idx}"
            raw_args = fn.get("arguments")
            args_error: str | None = None
            parsed_args: dict = {}
            if raw_args is None or raw_args == "":
                parsed_args = {}
            elif isinstance(raw_args, dict):
                parsed_args = raw_args
            else:
                try:
                    loaded = json.loads(raw_args)
                    if not isinstance(loaded, dict):
                        args_error = "Tool arguments must be a JSON object. Please retry with valid JSON object arguments."
                    else:
                        parsed_args = loaded
                except (json.JSONDecodeError, TypeError):
                    args_error = "Invalid JSON in tool arguments. Please retry with valid JSON object arguments."

            if args_error is not None:
                err_result = {"ok": False, "error": args_error}
                rec = {"tool_name": fn_name, "arguments": {}, "result": err_result}
                executed.append(rec)
                if executed_out is not None:
                    executed_out.append(rec)
                round_calls.append(rec)
                messages.append({
                    "role": "tool",
                    "tool_call_id": call_id,
                    "name": fn_name,
                    "content": json.dumps(err_result, ensure_ascii=False),
                })
                continue

            result = execute_tool(fn_name, parsed_args, session_id=session_id)
            clean_result = _strip_large_fields(result)
            rec = {"tool_name": fn_name, "arguments": parsed_args, "result": clean_result}
            executed.append(rec)
            if executed_out is not None:
                executed_out.append(rec)
            round_calls.append(rec)
            messages.append({
                "role": "tool",
                "tool_call_id": call_id,
                "name": fn_name,
                "content": json.dumps(clean_result, ensure_ascii=False),
            })
        sc_reply = _short_circuit_reply(round_calls)
        if sc_reply is not None:
            return sc_reply, executed, first_token_ms

    return "Done.", executed, (first_token_ms or 0.0)


def _call_gemini(
    cfg: dict,
    system_prompt: str,
    history: list[dict],
    timeout: float,
    session_id: str = "default",
    deadline: float | None = None,
    executed_out: list[dict] | None = None,
) -> tuple[str, list[dict], float]:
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
    gen_cfg: dict = {"temperature": 0.25, "maxOutputTokens": 450}
    model_lower = str(cfg.get("model") or "").lower()
    thinking_level = str(cfg.get("thinking_level") or "").strip().lower()
    thinking_budget_raw = cfg.get("thinking_budget", "")
    if thinking_budget_raw not in (None, ""):
        try:
            budget = int(thinking_budget_raw)
            if budget >= 0:
                gen_cfg["thinkingConfig"] = {"thinkingBudget": budget}
                if budget > 0:
                    gen_cfg["maxOutputTokens"] = 1024
        except (ValueError, TypeError):
            print(f"[LLM config] ignoring invalid thinking_budget for {cfg.get('name', cfg['model'])}", file=sys.stderr)
    elif thinking_level:
        if "gemini-2.5" in model_lower:
            # gemini-2.5 uses thinkingBudget instead of Gemini 3's thinkingLevel.
            budget_map = {"minimal": 0, "low": 256, "medium": 1024, "high": 2048}
            if thinking_level in budget_map:
                budget = budget_map[thinking_level]
                gen_cfg["thinkingConfig"] = {"thinkingBudget": budget}
                if budget > 0:
                    gen_cfg["maxOutputTokens"] = 1024
            else:
                print(f"[LLM config] ignoring unsupported thinking_level '{thinking_level}' for {cfg['model']}", file=sys.stderr)
        else:
            gen_cfg["thinkingConfig"] = {"thinkingLevel": thinking_level}
            gen_cfg["maxOutputTokens"] = 1024 if thinking_level not in ("minimal", "none", "off") else 768

    executed: list[dict] = []
    first_token_ms: float | None = None
    t_start = time.perf_counter()
    turn_deadline = deadline if deadline is not None else (time.monotonic() + max(timeout * 2.0, timeout))

    for round_idx in range(MAX_TOOL_ROUNDS + 1):
        remaining = turn_deadline - time.monotonic()
        if remaining <= 0.05:
            raise ProviderError("turn deadline exceeded")
        call_timeout = min(timeout, remaining)

        payload: dict = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": gen_cfg,
        }
        if round_idx < MAX_TOOL_ROUNDS:
            payload["tools"] = _gemini_tools()

        try:
            resp = _post_llm(url, call_timeout, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"timeout after {call_timeout:.1f}s") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"network error: {type(exc).__name__}") from exc

        if first_token_ms is None:
            first_token_ms = (time.perf_counter() - t_start) * 1000

        if resp.status_code != 200:
            raise ProviderError(f"HTTP {resp.status_code}")

        try:
            data = resp.json()
            if not isinstance(data, dict):
                raise TypeError("response JSON is not an object")
        except (ValueError, TypeError, AttributeError) as exc:
            raise ProviderError("unexpected JSON format") from exc

        prompt_fb = data.get("promptFeedback")
        if isinstance(prompt_fb, dict) and prompt_fb.get("blockReason"):
            raise ProviderError(f"prompt blocked ({prompt_fb['blockReason']})")

        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
            raise ProviderError("no candidates returned")

        cand = candidates[0]
        finish_reason = str(cand.get("finishReason") or "").strip().upper()
        if finish_reason in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
            raise ProviderError(f"blocked by finishReason={finish_reason}")
        if finish_reason == "MALFORMED_FUNCTION_CALL":
            raise ProviderError("malformed function call")

        content = cand.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list):
            if finish_reason == "MAX_TOKENS":
                raise ProviderError("truncated with no content (MAX_TOKENS)")
            raise ProviderError("unexpected JSON format")

        fcs = [p["functionCall"] for p in parts if isinstance(p, dict) and isinstance(p.get("functionCall"), dict)]
        if not fcs:
            text = " ".join(
                str(p.get("text", ""))
                for p in parts
                if isinstance(p, dict) and "text" in p and not p.get("thought")
            ).strip()
            if not text:
                if finish_reason == "MAX_TOKENS":
                    raise ProviderError("empty reply (MAX_TOKENS)")
                raise ProviderError("empty reply")
            return text, executed, first_token_ms

        if round_idx == MAX_TOOL_ROUNDS:
            print(f"[LLM] max tool rounds reached for {cfg.get('name', 'gemini')}; skipping remaining tool calls", file=sys.stderr)
            text = " ".join(
                str(p.get("text", ""))
                for p in parts
                if isinstance(p, dict) and "text" in p and not p.get("thought")
            ).strip()
            return text or "Done.", executed, first_token_ms

        contents.append({"role": "model", "parts": parts})
        response_parts = []
        round_calls = []
        for fc in fcs:
            fn_name = str(fc.get("name") or "")
            raw_args = fc.get("args")
            if raw_args is None:
                args: dict = {}
            elif isinstance(raw_args, dict):
                args = raw_args
            else:
                err_result = {"ok": False, "error": "Tool arguments must be an object. Please retry with valid object arguments."}
                rec = {"tool_name": fn_name, "arguments": {}, "result": err_result}
                executed.append(rec)
                if executed_out is not None:
                    executed_out.append(rec)
                round_calls.append(rec)
                fn_resp: dict = {"name": fn_name, "response": {"result": err_result}}
                if fc.get("id"):
                    fn_resp["id"] = fc["id"]
                response_parts.append({"functionResponse": fn_resp})
                continue

            result = execute_tool(fn_name, args, session_id=session_id)
            clean_result = _strip_large_fields(result)
            rec = {"tool_name": fn_name, "arguments": args, "result": clean_result}
            executed.append(rec)
            if executed_out is not None:
                executed_out.append(rec)
            round_calls.append(rec)
            fn_resp = {"name": fn_name, "response": {"result": clean_result}}
            if fc.get("id"):
                fn_resp["id"] = fc["id"]
            response_parts.append({"functionResponse": fn_resp})
        sc_reply = _short_circuit_reply(round_calls)
        if sc_reply is not None:
            return sc_reply, executed, first_token_ms
        contents.append({"role": "user", "parts": response_parts})

    return "Done.", executed, (first_token_ms or 0.0)


def run_with_fallback(
    system_prompt: str,
    history: list[dict],
    chain: list[dict] | None = None,
    timeout: float | None = None,
    provider_runner: Callable | None = None,
    session_id: str = "default",
    context_builder: Callable[[], str] | None = None,
) -> dict:
    """Try each provider in order; on HTTP 429, 503, 5xx, timeout, or error, try the next.

    Returns dict: {reply_text, tool_calls, provider_used, llm_first_token_ms, fallback_errors, fallback_notice}
    """
    providers = chain if chain is not None else load_chain_from_env()
    if not providers:
        raise AllProvidersFailedError("No LLM providers configured. Check LLM_CHAIN and LLM_* vars in .env.")

    req_timeout = _parse_timeout(timeout, default=7.0)
    total_budget = min(req_timeout * max(len(providers), 2), max(req_timeout * 3.0, 21.0))
    total_deadline = time.monotonic() + total_budget
    errors: list[str] = []
    all_executed: list[dict] = []

    for cfg in providers:
        label = f"{cfg['name']} ({cfg['model']})"
        if time.monotonic() >= total_deadline - 0.05:
            msg = f"{label}: turn deadline exceeded"
            errors.append(msg)
            print(f"[LLM fallback] {msg} -> stopping chain")
            break

        if errors and context_builder is not None:
            try:
                current_prompt = context_builder()
            except Exception:
                current_prompt = system_prompt
        else:
            current_prompt = system_prompt

        if all_executed:
            lines = []
            for tc in all_executed:
                res = tc.get("result")
                ok_flag = bool(res.get("ok", True)) if isinstance(res, dict) else True
                args_str = json.dumps(tc.get("arguments") or {}, ensure_ascii=False)
                lines.append(f"- {tc.get('tool_name')}({args_str}) -> ok={ok_flag}")
            current_prompt = (
                current_prompt
                + "\n\n[PREVIOUS_ATTEMPT_TOOLS_ALREADY_EXECUTED]\n"
                + "A previous model already executed these tools earlier in this turn. "
                + "Do NOT repeat them unnecessarily; continue from the updated session state:\n"
                + "\n".join(lines)
            )

        attempt_executed: list[dict] = []
        try:
            if provider_runner is not None:
                reply, tool_calls, first_ms = provider_runner(cfg, current_prompt, history, req_timeout)
            elif cfg["type"] == "gemini":
                reply, tool_calls, first_ms = _call_gemini(
                    cfg,
                    current_prompt,
                    history,
                    req_timeout,
                    session_id=session_id,
                    deadline=total_deadline,
                    executed_out=attempt_executed,
                )
            elif cfg["type"] == "openai_compat":
                reply, tool_calls, first_ms = _call_openai_compat(
                    cfg,
                    current_prompt,
                    history,
                    req_timeout,
                    session_id=session_id,
                    deadline=total_deadline,
                    executed_out=attempt_executed,
                )
            else:
                raise ProviderError(f"unsupported type '{cfg['type']}'")

            merged_tools = all_executed + (tool_calls if provider_runner is not None else attempt_executed)
            fallback_notice = ""
            if errors:
                fallback_notice = f"Primary model unavailable ({errors[0]}); switched to backup provider {label}."
            print(f"[LLM] answered by {label} in {first_ms:.0f} ms (tools={len(merged_tools)})")
            return {
                "reply_text": (reply or "Done.").strip(),
                "tool_calls": merged_tools,
                "provider_used": label,
                "llm_first_token_ms": round(first_ms, 1),
                "fallback_errors": errors,
                "fallback_notice": fallback_notice,
            }
        except ProviderError as exc:
            if attempt_executed:
                all_executed.extend(attempt_executed)
            msg = f"{label}: {exc}"
            errors.append(msg)
            print(f"[LLM fallback] {msg} -> trying next provider")

    raise AllProvidersFailedError("All LLM providers failed: " + " | ".join(errors))
