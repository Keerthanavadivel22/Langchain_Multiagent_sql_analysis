"""Ollama chat models.

Optimisations over the original module:
  * created lazily and cached (importing the package no longer builds 4 clients)
  * one client per role with sensible output caps (`num_predict`)
  * JSON mode for roles that must emit JSON (far fewer parse failures)
  * `keep_alive` keeps the model in memory between turns
  * explicit `num_ctx` (Ollama's default context is small)
  * connection / missing-model errors become readable messages
"""
from __future__ import annotations

import logging
import time
from functools import lru_cache
from typing import Sequence

import requests

from config import get_settings

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """A model call failed in a way the user can act on."""


# role -> (model family, JSON mode, max new tokens)
_ROLES = {
    "supervisor": ("general", True, 200),
    "sql": ("sql", True, 700),
    "analyst": ("general", False, 900),
    "visualization": ("general", True, 300),
    "finalizer": ("general", False, 900),
}


@lru_cache(maxsize=None)
def get_llm(role: str, loop_retry: bool = False):
    """Cached client for a role. ``loop_retry`` is the variant used after the model
    got stuck repeating itself: a little randomness and a stronger repeat penalty."""
    from langchain_ollama import ChatOllama  # lazy import

    family, json_mode, num_predict = _ROLES[role]
    s = get_settings()
    return ChatOllama(
        model=s.sql_model if family == "sql" else s.llm_model,
        base_url=s.ollama_base_url,
        temperature=0.4 if loop_retry else 0,
        repeat_penalty=1.3 if loop_retry else 1.1,
        num_ctx=s.llm_num_ctx,
        num_predict=num_predict,
        keep_alive=s.llm_keep_alive,
        format="json" if json_mode else None,
        client_kwargs={"timeout": s.llm_timeout_s},
    )


def _text(response) -> str:
    content = getattr(response, "content", response)
    if isinstance(content, list):
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return content if isinstance(content, str) else str(content)


def _translate(exc: Exception, role: str) -> LLMError:
    s = get_settings()
    text, name = str(exc), type(exc).__name__
    model = s.sql_model if _ROLES[role][0] == "sql" else s.llm_model
    if "connect" in name.lower() or "connection refused" in text.lower() or "connecterror" in name.lower():
        return LLMError(
            f"Cannot reach Ollama at {s.ollama_base_url}. Start it with `ollama serve` "
            "and check OLLAMA_BASE_URL."
        )
    if "not found" in text.lower() and "model" in text.lower():
        return LLMError(f"Ollama model '{model}' is not installed. Run: ollama pull {model}")
    if "repeat limit" in text.lower() or "prediction aborted" in text.lower():
        return LLMError(
            f"The model '{model}' got stuck repeating itself. Try rephrasing the question, "
            "or use a larger model (SQL_MODEL=qwen2.5-coder:7b)."
        )
    if "timeout" in name.lower() or "timed out" in text.lower():
        return LLMError(
            f"The model '{model}' took longer than {s.llm_timeout_s}s. Try a smaller model "
            "or raise LLM_TIMEOUT_SECONDS."
        )
    return LLMError(f"Model call failed ({name}): {text[:300]}")


def _is_loop_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "repeat limit" in text or "prediction aborted" in text


def invoke(role: str, messages: Sequence, retries: int = 1) -> str:
    """Call the model for ``role`` and return plain text. Raises LLMError.

    If Ollama aborts a run because the model started repeating itself, the call
    is retried with a repeat penalty and a little randomness.
    """
    last: LLMError | None = None
    loop_retry = False
    for attempt in range(retries + 1):
        try:
            text = _text(get_llm(role, loop_retry).invoke(list(messages))).strip()
            if text:
                return text
            last = LLMError("The model returned an empty response.")
            loop_retry = True               # empty output is often a degenerate run too
        except Exception as exc:  # noqa: BLE001 - translated below
            last = _translate(exc, role)
            if _is_loop_error(exc):
                loop_retry = True
            elif "not installed" in str(last) or "Cannot reach" in str(last):
                break  # retrying cannot help
        if attempt < retries:
            time.sleep(1.0)
    assert last is not None
    raise last


def check_ollama() -> dict:
    """Health check for the UI: is Ollama up and are the models pulled?"""
    s = get_settings()
    wanted = sorted({s.llm_model, s.sql_model})
    try:
        response = requests.get(f"{s.ollama_base_url}/api/tags", timeout=3)
        response.raise_for_status()
        installed = {m.get("name", "") for m in response.json().get("models", [])}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "missing": wanted, "error": f"Ollama not reachable ({type(exc).__name__})"}

    def present(model: str) -> bool:
        return model in installed or f"{model}:latest" in installed

    missing = [m for m in wanted if not present(m)]
    return {"ok": not missing, "missing": missing,
            "error": "" if not missing else "Missing models: " + ", ".join(missing)}
