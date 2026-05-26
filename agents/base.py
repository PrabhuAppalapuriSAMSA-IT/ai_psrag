"""
Base Agent gemeinsame Logik für alle Odoo-Agenten
"""

from langchain_ollama import OllamaEmbeddings
from langchain_openai import ChatOpenAI
from langchain_chroma import Chroma

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from ai_psrag.config import (
    OLLAMA_BASE_URL, LLM_BASE_URL, MODEL_CODE, MODEL_GENERAL, MODEL_EMBED,
    CHROMA_DB_PATH, MAX_CONTEXT_DOCS,
    ARTICLES_SEARCH_ENABLED, ARTICLES_CHROMA_PATH, ARTICLES_MAX_RESULTS,
)


class BaseAgent:
    def __init__(self, model=None, verbose=False):
        self.model    = model or MODEL_CODE
        self.verbose  = verbose
        self.llm      = ChatOpenAI(
            model=self.model,
            base_url=f"{LLM_BASE_URL}/v1",
            api_key="ollama",
            temperature=0.1,
            timeout=360,
        )
        self.vectorstore = self._load_vectorstore()

    def _load_vectorstore(self):
        if not CHROMA_DB_PATH.exists():
            return None
        try:
            embeddings = OllamaEmbeddings(
                model=MODEL_EMBED,
                base_url=OLLAMA_BASE_URL,
            )
            return Chroma(
                persist_directory=str(CHROMA_DB_PATH),
                embedding_function=embeddings,
                collection_name="odoo19_codebase",
            )
        except Exception:
            return None

    def retrieve_context(self, query, k=None):
        if not self.vectorstore:
            return []
        k = k or MAX_CONTEXT_DOCS
        return self.vectorstore.similarity_search(query, k=k)

    def fetch_article_candidates(self, query: str) -> list:
        """Return semantic candidates from ChromaDB — no access filtering yet.
        Fetch extra so Odoo validation has buffer to filter down to ARTICLES_MAX_RESULTS.
        """
        if not ARTICLES_SEARCH_ENABLED or not ARTICLES_CHROMA_PATH.exists():
            return []
        try:
            embeddings = OllamaEmbeddings(model=MODEL_EMBED, base_url=OLLAMA_BASE_URL)
            vs = Chroma(
                persist_directory=str(ARTICLES_CHROMA_PATH),
                embedding_function=embeddings,
                collection_name="odoo_knowledge_articles",
            )
            return vs.similarity_search(query, k=ARTICLES_MAX_RESULTS * 3)
        except Exception:
            return []

    def format_context(self, docs):
        if not docs:
            return "Kein Kontext aus der Codebase gefunden."
        parts = []
        for doc in docs:
            src = doc.metadata.get("source", "?")
            parts.append(f"--- {src} ---\n{doc.page_content}")
        return "\n\n".join(parts)