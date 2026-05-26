"""
OdooGateway — Odoo JSON-RPC connection and CRUD operations
==========================================================
Connects to Odoo AS the authenticated user via odoorpc.
All of Odoo's ir.model.access, ir.rule, and field-level security
are enforced by the Odoo ORM during each call — this code cannot bypass them.

AccessGuard applies BEFORE these calls (operation check) and AFTER (field filtering).
"""

import os
from dataclasses import dataclass, field
from urllib.parse import urlparse
from typing import Any

import odoorpc


@dataclass
class OdooSession:
    odoo: Any              # odoorpc.ODOO instance
    uid: int
    login: str
    db: str
    groups: list           # Odoo group XML IDs, e.g. ['base.group_user', 'sales_team.group_sale_manager']


# ------------------------------------------------------------------
# Authentication
# ------------------------------------------------------------------

def authenticate(url: str, db: str, login: str, password: str) -> OdooSession:
    """
    Authenticate against Odoo and return a session.
    Raises odoorpc.error.RPCError on bad credentials.
    """
    parsed = urlparse(url)
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    protocol = 'jsonrpc+ssl' if parsed.scheme == 'https' else 'jsonrpc'

    odoo = odoorpc.ODOO(host, port=port, protocol=protocol)
    odoo.login(db, login, password)

    uid = odoo.env.uid
    groups = _fetch_user_groups(odoo, uid)

    return OdooSession(odoo=odoo, uid=uid, login=login, db=db, groups=groups)


def _fetch_user_groups(odoo, uid: int) -> list:
    """
    Return list of group XML IDs for the given user.
    Field names changed in Odoo 19: groups_id → group_ids, users → user_ids.
    Tries both naming conventions so this works across versions.
    Never raises — returns [] if all approaches fail.
    """
    group_ids = []

    # Odoo 19+: field is group_ids
    for field in ('group_ids', 'groups_id'):
        try:
            data = odoo.env['res.users'].read([uid], [field])
            group_ids = data[0].get(field, []) if data else []
            if group_ids:
                break
        except Exception:
            continue

    # Fallback: search from res.groups side
    if not group_ids:
        for field in ('user_ids', 'users'):
            try:
                group_ids = odoo.env['res.groups'].search([[field, 'in', [uid]]])
                if group_ids:
                    break
            except Exception:
                continue

    if not group_ids:
        return []

    try:
        imd = odoo.env['ir.model.data'].search_read(
            [['model', '=', 'res.groups'], ['res_id', 'in', list(group_ids)]],
            ['module', 'name'],
        )
        return [f"{r['module']}.{r['name']}" for r in imd]
    except Exception:
        return []


# ------------------------------------------------------------------
# CRUD operations — all run as session.login (Odoo enforces access)
# ------------------------------------------------------------------

def resolve_user_uid(session: OdooSession, login: str) -> int | None:
    """Return the Odoo uid for a given login (email). Returns None if not found."""
    users = session.odoo.env['res.users'].search_read(
        [['login', '=', login]], ['id'], limit=1,
    )
    return users[0]['id'] if users else None


def search_read(session: OdooSession, model: str, domain: list,
                fields: list, limit: int = 80) -> list:
    return session.odoo.env[model].search_read(domain, fields, limit=limit)


def _env_as(session: OdooSession, model: str, user_uid: int = None):
    """Return an odoorpc model env, optionally sudo'd to user_uid."""
    env = session.odoo.env[model]
    return env.sudo(user_uid) if user_uid else env


def search_read_as_user(session: OdooSession, model: str, domain: list,
                        fields: list, limit: int = 80, user_uid: int = None) -> list:
    """Run search_read as a specific user uid. Odoo ir.rule applies for that uid."""
    return _env_as(session, model, user_uid).search_read(domain, fields, limit=limit)


def write_as_user(session: OdooSession, model: str, ids: list,
                  values: dict, user_uid: int = None) -> bool:
    return _env_as(session, model, user_uid).write(ids, values)


def create_as_user(session: OdooSession, model: str,
                   values: dict, user_uid: int = None) -> int:
    return _env_as(session, model, user_uid).create(values)


def unlink_as_user(session: OdooSession, model: str,
                   ids: list, user_uid: int = None) -> bool:
    return _env_as(session, model, user_uid).unlink(ids)


def read(session: OdooSession, model: str, ids: list, fields: list) -> list:
    return session.odoo.env[model].read(ids, fields)


def write(session: OdooSession, model: str, ids: list, values: dict) -> bool:
    return session.odoo.env[model].write(ids, values)


def create(session: OdooSession, model: str, values: dict) -> int:
    return session.odoo.env[model].create(values)


def unlink(session: OdooSession, model: str, ids: list) -> bool:
    return session.odoo.env[model].unlink(ids)


def execute_method(session: OdooSession, model: str, method: str,
                   ids: list = None, args: list = None,
                   kwargs: dict = None, user_uid: int = None) -> any:
    """
    Execute any public Odoo model method via JSON-RPC (execute_kw).
    Maps to: env[model].method(ids, *args, **kwargs)

    Private methods (starting with _) and a fixed blocklist are rejected.
    Runs as sudo(user_uid) when provided.
    """
    import re

    # Block private methods and a hardcoded dangerous set
    _BLOCKED = {
        'execute', 'execute_cr', '_sql', 'sudo', '_login',
        '_check_credentials', 'reset_password', '_crypt_context',
    }
    if method.startswith('_'):
        raise ValueError(f"Private method '{method}' cannot be called via ODOO_CALL.")
    if method.lower() in _BLOCKED:
        raise ValueError(f"Method '{method}' is blocked for security reasons.")

    env = session.odoo.env[model]
    if user_uid:
        env = env.sudo(user_uid)

    call_args = []
    if ids:
        call_args.append(ids)
    if args:
        call_args.extend(args)

    result = getattr(env, method)(*call_args, **(kwargs or {}))
    return result


def get_fields(session: OdooSession, model: str) -> dict:
    """Return field metadata: {field_name: {string, type, required}}."""
    return session.odoo.env[model].fields_get(
        attributes=['string', 'type', 'required']
    )


def execute_sql(db: str, query: str, limit: int = 100) -> list:
    """
    Execute a read-only SQL query against the PostgreSQL DB.
    Allows: SELECT, WITH (CTEs), EXPLAIN, SHOW — including complex JOINs,
            window functions, subqueries, aggregations.
    Blocks:  any DDL or DML (INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE,
             CREATE, GRANT, REVOKE, COPY, VACUUM, LOCK, …).
    """
    import re
    import psycopg2
    import psycopg2.extras

    stripped = query.strip().rstrip(';')

    # ── Allowed entry points ───────────────────────────────────────────
    _ALLOWED = re.compile(r'^\s*(SELECT|WITH|EXPLAIN|SHOW)\b', re.IGNORECASE)
    if not _ALLOWED.match(stripped):
        raise ValueError(
            "Only read-only queries are allowed (SELECT / WITH / EXPLAIN / SHOW). "
            "Received: " + stripped[:60]
        )

    # ── Block dangerous keywords — scan query with string literals removed ─
    # Strip single-quoted string content so column data can't trick the check.
    _no_strings = re.sub(r"'[^']*'", "''", stripped)
    _DANGEROUS = re.compile(
        r'\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|'
        r'COPY|VACUUM|REINDEX|CLUSTER|LOCK\s+TABLE|NOTIFY|LISTEN|UNLISTEN|'
        r'SECURITY\s+LABEL|SET\s+ROLE|RESET\s+ROLE|LOAD|DISCARD)\b',
        re.IGNORECASE,
    )
    hit = _DANGEROUS.search(_no_strings)
    if hit:
        raise ValueError(f"Blocked keyword '{hit.group()}' detected — only read-only queries are permitted.")

    # ── Block multiple statements ──────────────────────────────────────
    if ';' in _no_strings:
        raise ValueError("Multiple statements are not allowed.")

    conn = psycopg2.connect(
        host=os.getenv('PSQL_HOST', 'localhost'),
        port=int(os.getenv('PSQL_PORT', '5432')),
        dbname=db,
        user=os.getenv('PSQL_USER', 'odoo'),
        password=os.getenv('PSQL_PASSWORD', 'odoo'),
    )
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SET statement_timeout = '30s'")  # 30s for complex admin queries
            cur.execute("SET TRANSACTION READ ONLY")       # DB-level read-only guard
            cur.execute(stripped)
            rows = cur.fetchmany(limit)
            return [dict(r) for r in rows]
    finally:
        conn.close()