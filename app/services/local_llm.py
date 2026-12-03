from __future__ import annotations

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


def status() -> dict[str, Any]:
    try:
        response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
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
            "error": str(exc),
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
                pass

            # Conservative fallback for Python-style single quotes returned by some local models.
            try:
                decoded = ast.literal_eval(variant)
                if isinstance(decoded, dict):
                    return json.loads(json.dumps(decoded, ensure_ascii=False))
            except (ValueError, SyntaxError):
                pass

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
        'think': False,
        "options": {
            "temperature": float(temperature),
            "num_ctx": int(num_ctx),
        },
        "keep_alive": keep_alive,
    }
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
            timeout=float(request_timeout or OLLAMA_TIMEOUT),
        )
        # Older Ollama builds can reject a JSON Schema while accepting plain JSON mode.
        if response.status_code == 400 and isinstance(format_spec, dict):
            payload["format"] = "json"
            response = requests.post(
                f"{OLLAMA_BASE_URL}/api/generate",
                json=payload,
                timeout=float(request_timeout or OLLAMA_TIMEOUT),
            )
        response.raise_for_status()
        body = response.json()
        if body.get('error'):
            raise LocalLLMError(str(body['error']))
        if not str(body.get('response') or '').strip():
            raise LocalLLMError('The model returned an empty answer. Check its token budget and thinking mode.')
        return str(body.get("response") or "").strip()
    except Exception as exc:
        raise LocalLLMError(f"Ollama request failed for model {selected_model}: {exc}") from exc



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
    """Generate ordinary text without forcing a JSON response.

    This is deliberately used for short planning tasks where local models are
    more reliable with one-item-per-line protocols than with nested JSON.
    """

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
    """Generate a JSON object with resilient parsing and one or more repair passes.

    The function first asks Ollama for structured JSON. If the model still emits
    markdown, thinking tags, trailing commas or Python-style dictionaries, these
    are normalized locally. A final repair request is issued before failing.
    """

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
    raise LocalLLMError(f"Ollama returned invalid JSON after repair attempts. Preview: {preview}") from last_error
