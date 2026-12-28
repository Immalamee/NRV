from __future__ import annotations

import logging
import time
import os
import threading
from functools import wraps
import ast
import json
import re
from typing import Any

import requests

from app.config import (
    ARTICLE_LLM_NUM_PREDICT,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OLLAMA_NUM_CTX,
    OLLAMA_TIMEOUT,
)


class LocalLLMError(RuntimeError):
    pass


def _model_names(payload: dict[str, Any]) -> list[str]:
    return [str(item.get("name") or item.get("model") or "") for item in payload.get("models", []) if item]


_generation = threading.Lock()
_probe = threading.Lock()
_cache = None
_deadline = threading.local()
ENABLED = os.getenv("NRV_LLM_ENABLED", "1") != "0"
MAX_SECONDS = float(os.getenv("NRV_GENERATION_SECONDS", "90"))
CACHE_SECONDS = float(os.getenv("NRV_PROBE_CACHE_SECONDS", "10"))


def status():
    global _cache
    info = dict(available=False, configured_model=OLLAMA_MODEL, configured_model_installed=False)
    if not ENABLED:
        return dict(info, status="OFFLINE", reason="disabled")
    if _generation.locked():
        return dict(info, status="BUSY", reason="busy")
    with _probe:
        if _cache and time.monotonic() < _cache[0]:
            return _cache[1].copy()
        result = _status()
        if result.get("configured_model_installed"):
            result.update(status="READY")
        elif result.get("available"):
            result.update(status="ERROR", reason="model_missing")
        else:
            result.setdefault("status", "ERROR")
        result.pop("base_url", None)
        _cache = time.monotonic() + (1 if result["status"] == "READY" else CACHE_SECONDS), result
        return result.copy()


def _exclusive(function):
    @wraps(function)
    def generate(*args, **kwargs):
        if not ENABLED:
            raise LocalLLMError("OFFLINE")
        if not _generation.acquire(False):
            raise LocalLLMError("BUSY")
        try:
            _deadline.end = time.monotonic() + min(
                MAX_SECONDS, float(kwargs.get("timeout") or OLLAMA_TIMEOUT)
            )
            return function(*args, **kwargs)
        finally:
            _generation.release()

    return generate


def _remaining(timeout):
    seconds = min(
        float(timeout or OLLAMA_TIMEOUT), getattr(_deadline, "end", float("inf")) - time.monotonic()
    )
    if seconds <= 0:
        raise LocalLLMError("Generation timed out")
    return seconds


def _status() -> dict[str, Any]:
    try:
        response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=2)
        if not response.ok:
            return {
                "available": False,
                "status_code": response.status_code,
                "configured_model": OLLAMA_MODEL,
                "base_url": OLLAMA_BASE_URL,
            }
        models = _model_names(response.json())
        exact = OLLAMA_MODEL in models
        aliases = [name for name in models if name.split(":", 1)[0] == OLLAMA_MODEL.split(":", 1)[0]]
        return {
            "available": True,
            "configured_model": OLLAMA_MODEL,
            "configured_model_installed": exact,
            "compatible_models": aliases,
            "models": models,
            "base_url": OLLAMA_BASE_URL,
            "num_ctx": OLLAMA_NUM_CTX,
        }
    except Exception as exc:
        return {
            "available": False,
            "configured_model": OLLAMA_MODEL,
            "base_url": OLLAMA_BASE_URL,
            "status": "OFFLINE" if isinstance(exc, requests.ConnectionError) else "ERROR",
            "reason": "timeout"
            if isinstance(exc, requests.Timeout)
            else "offline"
            if isinstance(exc, requests.ConnectionError)
            else "invalid_response",
        }


def ollama_available(require_model: bool = False) -> bool:
    info = status()
    if not info.get("available"):
        return False
    return bool(info.get("configured_model_installed")) if require_model else True


def _strip_wrappers(raw: str) -> str:
    text = str(raw or "").strip().lstrip("\ufeff")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.I | re.S).strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _balanced_object_candidates(text: str) -> list[str]:
    candidates: list[str] = []
    start: int | None = None
    depth = 0
    in_string = False
    escaped = False

    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
            continue
        if char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start is not None:
                candidates.append(text[start : index + 1])
                start = None

    return candidates


def _repair_common_json(text: str) -> str:
    repaired = text.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
    repaired = re.sub(r"\bTrue\b", "true", repaired)
    repaired = re.sub(r"\bFalse\b", "false", repaired)
    repaired = re.sub(r"\bNone\b", "null", repaired)
    return repaired


def _decode_json_object(raw: str) -> dict[str, Any]:
    cleaned = _strip_wrappers(raw)
    candidates = [cleaned, *_balanced_object_candidates(cleaned)]
    seen: set[str] = set()

    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        for variant in (candidate, _repair_common_json(candidate)):
            try:
                decoded = json.loads(variant)
                if isinstance(decoded, dict):
                    return decoded
            except json.JSONDecodeError:
                logging.getLogger(__name__).debug("Разбор ответа модели", exc_info=True)

            try:
                decoded = ast.literal_eval(variant)
                if isinstance(decoded, dict):
                    return json.loads(json.dumps(decoded, ensure_ascii=False))
            except (ValueError, SyntaxError):
                logging.getLogger(__name__).debug("Повторный разбор JSON", exc_info=True)

    raise LocalLLMError("Ollama returned invalid JSON")


def _request_generate(
    *,
    prompt: str,
    system: str | None,
    selected_model: str,
    temperature: float,
    num_ctx: int,
    format_spec: str | dict[str, Any],
    num_predict: int | None = None,
    keep_alive: str = "20m",
    request_timeout: float | None = None,
) -> str:
    payload: dict[str, Any] = {
        "model": selected_model,
        "prompt": prompt,
        "stream": False,
        "think": False,
        "options": {
            "temperature": float(temperature),
            "num_ctx": int(num_ctx),
        },
        "keep_alive": keep_alive,
    }
    if os.getenv("NRV_LLM_CPU") == "1":
        payload["options"]["num_gpu"] = 0
    if num_predict is not None:
        payload["options"]["num_predict"] = max(64, int(num_predict))
    if format_spec:
        payload["format"] = format_spec
    if system:
        payload["system"] = system

    try:
        response = requests.post(
            f"{OLLAMA_BASE_URL}/api/generate",
            json=payload,
            timeout=_remaining(request_timeout),
        )
        # Старые версии Ollama могут принимать JSON, но отклонять запрос со схемой
        if response.status_code == 400 and isinstance(format_spec, dict):
            payload["format"] = "json"
            response = requests.post(
                f"{OLLAMA_BASE_URL}/api/generate",
                json=payload,
                timeout=_remaining(request_timeout),
            )
        response.raise_for_status()
        body = response.json()
        if body.get("error"):
            raise LocalLLMError(str(body["error"]))
        if not str(body.get("response") or "").strip():
            raise LocalLLMError(
                "The model returned an empty answer. Check its token budget and thinking mode."
            )
        return str(body.get("response") or "").strip()
    except Exception as exc:
        logging.getLogger(__name__).debug("Ollama generation", exc_info=True)
        raise LocalLLMError(
            "Generation timed out" if isinstance(exc, requests.Timeout) else "Generation failed"
        ) from exc


@_exclusive
def generate_text(
    prompt: str,
    system: str | None = None,
    model: str | None = None,
    *,
    temperature: float = 0.1,
    num_ctx: int | None = None,
    num_predict: int = 320,
    timeout: float | None = None,
) -> str:

    selected_model = model or OLLAMA_MODEL
    selected_ctx = int(num_ctx or OLLAMA_NUM_CTX)
    return _request_generate(
        prompt=prompt,
        system=system,
        selected_model=selected_model,
        temperature=temperature,
        num_ctx=selected_ctx,
        format_spec="",
        num_predict=num_predict,
        request_timeout=timeout,
    ).strip()


@_exclusive
def generate_json(
    prompt: str,
    system: str | None = None,
    model: str | None = None,
    *,
    temperature: float = 0.05,
    num_ctx: int | None = None,
    schema: dict[str, Any] | None = None,
    max_retries: int = 2,
    num_predict: int | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:

    selected_model = model or OLLAMA_MODEL
    selected_ctx = int(num_ctx or OLLAMA_NUM_CTX)
    format_spec: str | dict[str, Any] = schema or "json"
    current_prompt = prompt
    last_raw = ""
    last_error: Exception | None = None

    for attempt in range(max(0, int(max_retries)) + 1):
        last_raw = _request_generate(
            prompt=current_prompt,
            system=system,
            selected_model=selected_model,
            temperature=temperature if attempt == 0 else 0.0,
            num_ctx=selected_ctx,
            format_spec=format_spec,
            num_predict=num_predict if num_predict is not None else ARTICLE_LLM_NUM_PREDICT,
            request_timeout=timeout,
        )
        try:
            return _decode_json_object(last_raw)
        except LocalLLMError as exc:
            last_error = exc
            if attempt >= max_retries:
                break
            schema_hint = json.dumps(schema, ensure_ascii=False)[:6000] if schema else "JSON object"
            current_prompt = (
                "Исправь следующий ответ в строго валидный JSON-объект. "
                "Не добавляй комментарии, Markdown и пояснения. Не меняй смысл.\n"
                f"Ожидаемая схема: {schema_hint}\n"
                "Невалидный ответ:\n---\n"
                f"{last_raw[:16000]}\n---"
            )

    preview = _strip_wrappers(last_raw)[:400].replace("\n", " ")
    raise LocalLLMError(
        f"Ollama returned invalid JSON after repair attempts. Preview: {preview}"
    ) from last_error
