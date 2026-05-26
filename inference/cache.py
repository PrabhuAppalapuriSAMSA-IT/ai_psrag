"""Redis-backed response cache for LLM completions.

Falls back to a disabled no-op cache if redis isn't installed or the server is
unreachable, so this module never breaks the inference path."""

import os
import json
import hashlib
import logging

_logger = logging.getLogger(__name__)

try:
    import redis
except ImportError:
    redis = None


class ResponseCache:
    """Hash-keyed cache for chat completion responses.

    Key = SHA-256 of (model, messages, temperature, max_tokens).
    Value = the assistant's response text.
    TTL is configurable; default 1 hour matches portal FAQ patterns."""

    def __init__(self, url=None, ttl=3600, prefix="psrag:"):
        self.ttl = ttl
        self.prefix = prefix
        self._r = None
        if redis is None:
            _logger.info("PSRAG cache: redis library not installed; cache disabled")
            return
        url = url or os.environ.get("REDIS_URL", "redis://localhost:6379/0")
        try:
            self._r = redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
            self._r.ping()
            _logger.info(f"PSRAG cache: connected to {url}, ttl={ttl}s")
        except Exception as e:
            _logger.warning(f"PSRAG cache: Redis unreachable ({e}); cache disabled")
            self._r = None

    @property
    def enabled(self):
        return self._r is not None

    def _key(self, payload):
        # Only hash the cache-relevant fields, not transient flags like `stream`
        canonical = {
            "model": payload.get("model"),
            "messages": payload.get("messages"),
            "temperature": payload.get("temperature"),
            "max_tokens": payload.get("max_tokens"),
        }
        h = hashlib.sha256(json.dumps(canonical, sort_keys=True).encode()).hexdigest()
        return f"{self.prefix}{h}"

    def get(self, payload):
        if not self._r:
            return None
        try:
            val = self._r.get(self._key(payload))
            return val.decode("utf-8") if val else None
        except Exception as e:
            _logger.debug(f"cache get failed: {e}")
            return None

    def set(self, payload, response):
        if not self._r:
            return
        try:
            self._r.setex(self._key(payload), self.ttl, response)
        except Exception as e:
            _logger.debug(f"cache set failed: {e}")