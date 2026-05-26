"""
Central Configuration:  Odoo 19.0 PSRAG Assistant
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

# Paths
BASE_DIR         = Path(__file__).parent
ODOO_BASE        = Path(os.getenv("ODOO_BASE", "/Users/admin/PycharmProjects/19.0"))
ODOO_BASE_18     = Path(os.getenv("ODOO_BASE_18", "/Users/admin/PycharmProjects/18.0"))
CHROMA_DB_PATH   = Path(os.getenv("CHROMA_DB_PATH",   BASE_DIR / "data" / "chroma_db"))
ACCESS_RULES_PATH = Path(os.getenv("ACCESS_RULES_PATH", BASE_DIR / "access_rules.yaml"))

# Odoo RPC connection (used by OdooAgent)
ODOO_URL      = os.getenv("ODOO_URL", "http://localhost:8069")
ODOO_DB       = os.getenv("ODOO_DB", "")

# Model  edit here to switch models
OLLAMA_BASE_URL = "http://localhost:11434"
LLM_BASE_URL    = "http://localhost:11434"
MODEL_CODE      = "psrag-assistant:q4km"
MODEL_GENERAL   = MODEL_CODE
MODEL_EMBED     = "nomic-embed-text"
ODOO_DESIGN_THEMES = "design-themes"

# WhatsApp trigger keyword — the @mention that activates the agent
WA_TRIGGER = os.getenv("WA_TRIGGER", "@psragent")

# Optional Claude API
ANTHROPIC_API_KEY   = os.getenv("ANTHROPIC_API_KEY", "")
SESSION_PERSIST_DIR = Path(os.getenv("SESSION_PERSIST_DIR", str(BASE_DIR / "data" / "sessions")))

# RAG settings
CHUNK_SIZE       = 1200   # larger chunks → fewer total chunks → faster ingest
CHUNK_OVERLAP    = 150
MAX_CONTEXT_DOCS = 8

# Knowledge Article search via ChromaDB (set ARTICLES_SEARCH_ENABLED=true in .env to activate)
# Requires: python3 ai_psrag/training/extract_odoo_data.py to have been run first
ARTICLES_SEARCH_ENABLED = os.getenv("ARTICLES_SEARCH_ENABLED", "false").lower() == "true"
ARTICLES_CHROMA_PATH    = Path(os.getenv("ARTICLES_CHROMA_PATH",
                               str(CHROMA_DB_PATH.parent / "chroma_articles")))
ARTICLES_MAX_RESULTS    = int(os.getenv("ARTICLES_MAX_RESULTS", "5"))

# Odoo specific context paths indexed into ChromaDB for RAG
INGEST_PATHS = [
    # Odoo 19.0
    ODOO_BASE / "c19.0" / "addons",         # community addons
    ODOO_BASE / "e19.0",                    # enterprise addons
    ODOO_BASE / "design-themes",            # website design themes
    ODOO_BASE / "psrag",                    # PSRAG custom addons

    # Odoo 18.0
    ODOO_BASE_18 / "c18.0" / "addons",     # community addons
    ODOO_BASE_18 / "e18.0",                # enterprise addons


    # Official docs (cloned by extract_odoo_docs.py)
    BASE_DIR / "training" / "docs" / "18.0",
    BASE_DIR / "training" / "docs" / "19.0",
]

# Include file types — NO .po (translation noise) or .json (manifest noise)
INGEST_EXTENSIONS = {
    ".py", ".xml", ".csv",  # Core: logic, views, security
    ".js",                  # Frontend: OWL / JS widgets
    ".md", ".rst",          # Documentation
}

# Exclude directories — each entry must be a single path component (no slashes)
# because the check uses `name in f.parts` which matches individual dir names
INGEST_EXCLUDE_DIRS = {
    "__pycache__", ".git", "node_modules",
    "static",       # JS libs, CSS, images — no knowledge value
    "i18n",         # translation .po files — thousands of them, noise only
    "tests", "test",
    "migrations",
    "doc",
    "chroma_db",
}