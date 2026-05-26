"""PSRAG inference helpers — vLLM/Ollama OpenAI-compatible client with cache.

Both vLLM and Ollama expose the same /v1/chat/completions endpoint, so the same
client works for either. Point ai_psrag.config.LLM_BASE_URL at the active backend.

Use chat() for cacheable portal queries; stream_chat() for SSE/streaming.
"""

from ai_psrag.inference.llm import chat, stream_chat, LLMBusy
from ai_psrag.inference.cache import ResponseCache

__all__ = ["chat", "stream_chat", "ResponseCache", "LLMBusy"]