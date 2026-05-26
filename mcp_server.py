"""
PSRAG MCP Server
================
Exposes ChromaDB knowledge search + Odoo CRUD as MCP tools.
Access rules from access_rules.yaml are enforced on all Odoo operations.

Tools:
  search_knowledge  — semantic search over the ChromaDB codebase index
  search_articles   — search Odoo Knowledge Articles with access rule enforcement
  odoo_search       — search Odoo records (ODOO_SEARCH)
  odoo_read         — read a specific record by id (ODOO_READ)
  odoo_write        — update a record (ODOO_WRITE)
  odoo_create       — create a record (ODOO_CREATE)
  odoo_fields       — list fields on a model (ODOO_FIELDS)
  odoo_sql          — SELECT query against local PostgreSQL (ODOO_SQL)

Registration in Claude Code — add to ~/.claude.json:
  {
    "mcpServers": {
      "psrag": {
        "command": "python3",
        "args": ["/Users/admin/PycharmProjects/19.0/ai_psrag/mcp_server.py"],
        "env": {
          "ODOO_URL":      "http://localhost:8069",
          "ODOO_DB":       "samsa-gmbh",
          "ODOO_USER":     "admin",
          "ODOO_PASSWORD": "admin"
        }
      }
    }
  }

Or use project-local .mcp.json at the project root.
"""

import ast
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")

from mcp.server.fastmcp import FastMCP

from ai_psrag.config import (
    ODOO_URL, ODOO_DB, CHROMA_DB_PATH, MODEL_EMBED, OLLAMA_BASE_URL,
    MAX_CONTEXT_DOCS,
)
from ai_psrag.odoo_gateway import (
    authenticate, search_read, read, write, create, get_fields, execute_sql,
    OdooSession,
)
from ai_psrag.access_guard import AccessGuard

# ── Startup: authenticate once, load ChromaDB once ────────────────────────────

mcp = FastMCP("psrag")

_session: OdooSession | None = None
_guard: AccessGuard | None = None
_vectorstore = None


def _get_session() -> OdooSession:
    global _session
    if _session is None:
        url  = os.getenv("ODOO_URL",      ODOO_URL)
        db   = os.getenv("ODOO_DB",       ODOO_DB)
        user = os.getenv("ODOO_USER",     "admin")
        pwd  = os.getenv("ODOO_PASSWORD", "admin")
        _session = authenticate(url, db, user, pwd)
    return _session


def _get_guard() -> AccessGuard:
    global _guard
    if _guard is None:
        _guard = AccessGuard(_get_session())
    return _guard


def _get_vectorstore():
    global _vectorstore
    if _vectorstore is None and CHROMA_DB_PATH.exists():
        try:
            from langchain_community.embeddings import OllamaEmbeddings
            from langchain_chroma import Chroma
            embeddings = OllamaEmbeddings(model=MODEL_EMBED, base_url=OLLAMA_BASE_URL)
            _vectorstore = Chroma(
                persist_directory=str(CHROMA_DB_PATH),
                embedding_function=embeddings,
                collection_name="odoo19_codebase",
            )
        except Exception as e:
            return None
    return _vectorstore


def _eval(s: str):
    try:
        return ast.literal_eval(s)
    except Exception:
        return s


def _fmt_records(records: list, model: str, session: OdooSession, guard: AccessGuard) -> str:
    if not records:
        return "No records found."
    lines = [f"[{model}] {len(records)} record(s):"]
    for r in records:
        filtered = guard.filter_record(session.login, session.groups, model, r)
        lines.append("  " + "  |  ".join(f"{k}: {v}" for k, v in filtered.items()))
    return "\n".join(lines)


# ── Tools ──────────────────────────────────────────────────────────────────────

@mcp.tool()
def search_knowledge(query: str, k: int = 8) -> str:
    """
    Semantic search over the indexed Odoo codebase and documentation (ChromaDB).
    Use this to answer questions about Odoo code patterns, module structure,
    field definitions, view XML, Python methods, or documentation.

    Args:
        query: Natural language question or keyword search
        k:     Number of results to return (default 8)
    """
    vs = _get_vectorstore()
    if vs is None:
        return "ChromaDB not available. Run: python3 ai_psrag/context/ingest.py"

    docs = vs.similarity_search(query, k=k)
    if not docs:
        return "No relevant documents found."

    parts = []
    for doc in docs:
        src = doc.metadata.get("source", "?")
        parts.append(f"--- {src} ---\n{doc.page_content}")
    return "\n\n".join(parts)


@mcp.tool()
def search_articles(query: str, user_type: str = "internal", limit: int = 10) -> str:
    """
    Search Odoo Knowledge Articles and return only those the requesting user
    is allowed to see, based on Odoo visibility rules.

    Visibility levels in Odoo 19:
      'workspace' — internal users only (employees)
      'members'   — specific invited members only
      'portal'    — portal users + internal users

    Args:
        query:     Search term (matched against article name and body)
        user_type: 'portal' or 'internal' — determines which articles are shown
        limit:     Max articles to return (default 10)
    """
    session = _get_session()

    # Portal users may only see articles explicitly shared with portal
    if user_type == "portal":
        visibility_domain = [["visibility", "=", "portal"]]
    else:
        # Internal users see workspace + portal articles (members articles require membership check)
        visibility_domain = [["visibility", "in", ["workspace", "portal"]]]

    domain = visibility_domain + [
        "|",
        ["name", "ilike", query],
        ["body", "ilike", query],
    ]

    try:
        records = search_read(
            session,
            "knowledge.article",
            domain,
            ["name", "body", "visibility", "parent_id"],
            limit,
        )
    except Exception as e:
        return f"[Odoo error] {e}"

    if not records:
        return f"No knowledge articles found matching '{query}' for {user_type} users."

    _strip_tags = re.compile(r"<[^>]+>")

    parts = [f"Found {len(records)} article(s) for '{query}':"]
    for art in records:
        name = art.get("name", "Untitled")
        body_html = art.get("body") or ""
        body_text = re.sub(_strip_tags, " ", body_html)
        body_text = re.sub(r"\s+", " ", body_text).strip()
        # Truncate long bodies to keep context manageable
        if len(body_text) > 800:
            body_text = body_text[:800] + "…"
        parent = art.get("parent_id")
        parent_str = f" (under: {parent[1]})" if parent else ""
        parts.append(f"\n## {name}{parent_str}\n{body_text}")

    return "\n".join(parts)


@mcp.tool()
def odoo_search(model: str, domain: str = "[]", fields: str = "[]", limit: int = 20) -> str:
    """
    Search Odoo records using the ORM (respects ir.model.access and ir.rule).
    Access rules from access_rules.yaml are also applied.

    Args:
        model:  Odoo model name, e.g. 'sale.order'
        domain: Python list of domain triples, e.g. "[['state','=','sale']]"
        fields: Python list of field names, e.g. "['name','partner_id','amount_total']"
        limit:  Max records to return (default 20)
    """
    session = _get_session()
    guard   = _get_guard()

    if not guard.check_operation(session.login, session.groups, model, 'read'):
        return f"[DENIED] read on {model} not permitted for {session.login}"

    domain_val  = _eval(domain)
    raw_fields  = _eval(fields)
    safe_fields = guard.filter_fields(session.login, session.groups, model, raw_fields)

    try:
        records = search_read(session, model, domain_val, safe_fields, limit)
        return _fmt_records(records, model, session, guard)
    except Exception as e:
        return f"[Odoo error] {e}"


@mcp.tool()
def odoo_read(model: str, record_id: int, fields: str = "[]") -> str:
    """
    Read a specific Odoo record by its database id.
    Access rules from access_rules.yaml are applied.

    Args:
        model:     Odoo model name, e.g. 'res.partner'
        record_id: The record's database id
        fields:    Python list of field names to return
    """
    session = _get_session()
    guard   = _get_guard()

    if not guard.check_operation(session.login, session.groups, model, 'read'):
        return f"[DENIED] read on {model} not permitted for {session.login}"

    raw_fields  = _eval(fields)
    safe_fields = guard.filter_fields(session.login, session.groups, model, raw_fields)

    try:
        records = read(session, model, [record_id], safe_fields)
        return _fmt_records(records, model, session, guard)
    except Exception as e:
        return f"[Odoo error] {e}"


@mcp.tool()
def odoo_write(model: str, record_id: int, values: str) -> str:
    """
    Update an Odoo record. Restricted fields are stripped by access_rules.yaml.

    Args:
        model:     Odoo model name, e.g. 'sale.order'
        record_id: The record's database id
        values:    Python dict of field values, e.g. "{'note': 'reviewed'}"
    """
    session = _get_session()
    guard   = _get_guard()

    if not guard.check_operation(session.login, session.groups, model, 'write'):
        return f"[DENIED] write on {model} not permitted for {session.login}"

    vals = _eval(values)
    if not isinstance(vals, dict):
        return "[Error] values must be a Python dict"

    safe_vals, stripped = guard.filter_write_values(session.login, session.groups, model, vals)
    if not safe_vals:
        return f"[DENIED] all fields are restricted for {session.login}"

    try:
        write(session, model, [record_id], safe_vals)
        note = f" (stripped: {stripped})" if stripped else ""
        return f"Written: {model} id={record_id}{note}"
    except Exception as e:
        return f"[Odoo error] {e}"


@mcp.tool()
def odoo_create(model: str, values: str) -> str:
    """
    Create a new Odoo record. Restricted fields are stripped by access_rules.yaml.

    Args:
        model:  Odoo model name, e.g. 'res.partner'
        values: Python dict of field values
    """
    session = _get_session()
    guard   = _get_guard()

    if not guard.check_operation(session.login, session.groups, model, 'create'):
        return f"[DENIED] create on {model} not permitted for {session.login}"

    vals = _eval(values)
    if not isinstance(vals, dict):
        return "[Error] values must be a Python dict"

    safe_vals, stripped = guard.filter_write_values(session.login, session.groups, model, vals)

    try:
        new_id = create(session, model, safe_vals)
        note   = f" (stripped: {stripped})" if stripped else ""
        return f"Created: {model} id={new_id}{note}"
    except Exception as e:
        return f"[Odoo error] {e}"


@mcp.tool()
def odoo_fields(model: str) -> str:
    """
    List all available fields on an Odoo model with their types.
    Only fields permitted by access_rules.yaml are shown.

    Args:
        model: Odoo model name, e.g. 'account.move'
    """
    session = _get_session()
    guard   = _get_guard()

    if not guard.check_operation(session.login, session.groups, model, 'read'):
        return f"[DENIED] read on {model} not permitted for {session.login}"

    try:
        all_fields = get_fields(session, model)
        visible    = guard.filter_fields(session.login, session.groups, model, list(all_fields.keys()))
        lines      = [f"[{model}] {len(visible)} visible fields:"]
        for name in visible:
            info = all_fields[name]
            req  = " *required" if info.get('required') else ""
            lines.append(f"  {name}: {info.get('type')}{req} — {info.get('string')}")
        return "\n".join(lines)
    except Exception as e:
        return f"[Odoo error] {e}"


@mcp.tool()
def odoo_sql(query: str, limit: int = 100) -> str:
    """
    Run a read-only SELECT query directly against the local PostgreSQL database.
    Only works for locally hosted Odoo (not odoo.sh). SELECT only — no writes.
    Use for: debugging data issues, checking ir_model_data, complex JOINs,
    inspecting table structure, finding duplicates.

    Args:
        query: A SELECT SQL statement
        limit: Max rows to return (default 100)
    """
    session = _get_session()

    try:
        rows = execute_sql(session.db, query, limit)
        if not rows:
            return "SQL: no rows returned."
        lines = [f"SQL result: {len(rows)} row(s)"]
        for row in rows:
            lines.append("  " + "  |  ".join(f"{k}: {v}" for k, v in row.items()))
        return "\n".join(lines)
    except Exception as e:
        err = str(e)
        if 'Connection refused' in err or 'could not connect' in err.lower():
            return "[SQL not available] Direct DB access not supported on cloud-hosted Odoo. Use odoo_search instead."
        return f"[SQL error] {err}"


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    mcp.run()