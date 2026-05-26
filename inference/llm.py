"""HTTP client for vLLM / Ollama OpenAI-compatible chat completions.

chat()        — synchronous completion, cacheable. Use for portal Q&A.
stream_chat() — yields content deltas as they arrive. Use for SSE endpoints.

Both functions retry on 503/429/timeout with exponential backoff, so transient
vLLM-busy conditions don't surface as user-visible errors during peak portal load.
"""

import os
import json
import time
import logging
from typing import Iterator, Optional

import requests

from ai_psrag.config import LLM_BASE_URL, MODEL_CODE
from ai_psrag.inference.cache import ResponseCache

_logger = logging.getLogger(__name__)

_CACHE = ResponseCache()

DEFAULT_TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "120"))
DEFAULT_RETRIES = int(os.environ.get("LLM_RETRIES", "2"))


class LLMBusy(RuntimeError):
    """Raised when vLLM remains busy/unreachable after all retries.

    Callers (e.g., portal endpoints) should catch this and return a friendly
    'service busy, please retry' response rather than a 5xx."""


def chat(
    messages: list,
    model: Optional[str] = None,
    temperature: float = 0.1,
    max_tokens: int = 2048,
    use_cache: bool = True,
    timeout: float = DEFAULT_TIMEOUT,
) -> str:
    """Single-shot chat completion. Returns the assistant text content.

    Pass use_cache=False for personalized queries that include per-user data —
    cache hits across users would leak information."""
    payload = {
        "model": model or MODEL_CODE,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    if use_cache:
        cached = _CACHE.get(payload)
        if cached is not None:
            return cached

    response = _post_with_retry(payload, timeout=timeout)
    text = response["choices"][0]["message"]["content"]

    if use_cache:
        _CACHE.set(payload, text)
    return text


def stream_chat(
    messages: list,
    model: Optional[str] = None,
    temperature: float = 0.1,
    max_tokens: int = 2048,
    timeout: float = DEFAULT_TIMEOUT,
) -> Iterator[str]:
    """Stream content deltas. Caller is responsible for joining and forwarding.

    Streaming does not use the cache — partial responses can't be cached safely."""
    payload = {
        "model": model or MODEL_CODE,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }

    url = f"{LLM_BASE_URL}/v1/chat/completions"
    try:
        with requests.post(url, json=payload, timeout=timeout, stream=True) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line:
                    continue
                line = line.decode("utf-8").strip()
                if not line.startswith("data: "):
                    continue
                data = line[6:]
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                    delta = chunk["choices"][0]["delta"].get("content")
                    if delta:
                        yield delta
                except (json.JSONDecodeError, KeyError, IndexError):
                    continue
    except (requests.Timeout, requests.ConnectionError) as e:
        raise LLMBusy(f"streaming failed: {e}") from e


def _post_with_retry(payload, timeout=DEFAULT_TIMEOUT, retries=DEFAULT_RETRIES):
    """POST with exponential backoff on 503/429 (vLLM-busy) and transient network errors."""
    url = f"{LLM_BASE_URL}/v1/chat/completions"
    last_exc = None
    for attempt in range(retries + 1):
        try:
            resp = requests.post(url, json=payload, timeout=timeout)
            if resp.status_code in (429, 503):
                wait = min(2 ** attempt, 10)
                _logger.warning(f"LLM busy ({resp.status_code}); retry in {wait}s "
                                f"(attempt {attempt + 1}/{retries + 1})")
                time.sleep(wait)
                last_exc = LLMBusy(f"server returned {resp.status_code}")
                continue
            resp.raise_for_status()
            return resp.json()
        except (requests.Timeout, requests.ConnectionError) as e:
            last_exc = e
            if attempt < retries:
                wait = min(2 ** attempt, 10)
                _logger.warning(f"LLM request failed ({e}); retry in {wait}s")
                time.sleep(wait)
                continue
    raise LLMBusy(f"LLM call failed after {retries + 1} attempts: {last_exc}")