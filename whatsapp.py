"""
WhatsApp Cloud API integration for PSRAG Assistant.

Service team members send "@psragent <query>" in a closed WhatsApp service group.
The agent reads the recent group chat context, resolves the sender by phone,
and replies with "🤖 PSRAI: <answer>".

Required .env variables:
  WHATSAPP_PHONE_ID      — from Meta → WhatsApp → API Setup
  WHATSAPP_TOKEN         — permanent system user access token
  WHATSAPP_VERIFY_TOKEN  — any secret string for webhook verification
  ODOO_PORTAL_BASE       — public Odoo URL e.g. https://yourcompany.odoo.com
  WA_CONTEXT_WINDOW      — how many recent messages to include as context (default 30)
"""

import os
import httpx
from collections import deque
from datetime import datetime
from typing import Optional

from ai_psrag.config import WA_TRIGGER

WHATSAPP_API_URL  = "https://graph.facebook.com/v19.0"
PHONE_NUMBER_ID   = os.getenv("WHATSAPP_PHONE_ID", "")
ACCESS_TOKEN      = os.getenv("WHATSAPP_TOKEN", "")
VERIFY_TOKEN      = os.getenv("WHATSAPP_VERIFY_TOKEN", "psragent-verify")
ODOO_PORTAL_BASE  = os.getenv("ODOO_PORTAL_BASE", os.getenv("ODOO_URL", "http://localhost:8069"))
MENTION_TRIGGER   = WA_TRIGGER
CONTEXT_WINDOW    = int(os.getenv("WA_CONTEXT_WINDOW", "30"))
REPLY_PREFIX      = "🤖 PSRAI:\n"

# Standard Odoo portal URL patterns
PORTAL_URL_MAP = {
    "sale.order":        "/my/orders/{id}",
    "account.move":      "/my/invoices/{id}",
    "helpdesk.ticket":   "/my/tickets/{id}",
    "stock.picking":     "/my/picking/{id}",
    "purchase.order":    "/my/rfq/{id}",
    "product.template":  "/shop/product/{id}",
    "knowledge.article": "/knowledge/article/{id}",
}

# Rolling group chat buffer: group_id → deque of message dicts
# Each entry: {name, phone, body, ts}
_group_buffers: dict = {}


def _get_buffer(group_id: str) -> deque:
    if group_id not in _group_buffers:
        _group_buffers[group_id] = deque(maxlen=CONTEXT_WINDOW)
    return _group_buffers[group_id]


def record_message(group_id: str, name: str, phone: str, body: str, ts: int):
    """Append a message to the group buffer regardless of whether it's an @mention."""
    buf = _get_buffer(group_id)
    buf.append({"name": name, "phone": phone, "body": body, "ts": ts})


def build_context_block(group_id: str) -> str:
    """Format the recent group messages as a readable context block."""
    buf = _get_buffer(group_id)
    if not buf:
        return ""
    lines = ["=== Recent group chat ==="]
    for entry in buf:
        time_str = datetime.fromtimestamp(entry["ts"]).strftime("%H:%M")
        label = entry["name"] or entry["phone"]
        lines.append(f"[{time_str}] {label}: {entry['body']}")
    lines.append("=" * 27)
    return "\n".join(lines)


def portal_url(model: str, record_id: int) -> Optional[str]:
    pattern = PORTAL_URL_MAP.get(model)
    if not pattern:
        return None
    return ODOO_PORTAL_BASE + pattern.format(id=record_id)


def portal_url_table() -> str:
    """Return a compact URL pattern table for injection into the system prompt.
    Curly braces are doubled so LangChain does not treat {id} as a template variable."""
    lines = []
    for model, pattern in PORTAL_URL_MAP.items():
        escaped = pattern.replace("{", "{{").replace("}", "}}")
        lines.append(f"  {model} → {ODOO_PORTAL_BASE}{escaped}")
    return "\n".join(lines)


def parse_mention(text: str) -> Optional[str]:
    """Return the query text after @psragent, or None if not a @psragent message."""
    lower = text.strip().lower()
    trigger = MENTION_TRIGGER.lower()
    if trigger not in lower:
        return None
    idx = lower.index(trigger)
    query = text[idx + len(MENTION_TRIGGER):].strip()
    return query or None


def send_whatsapp(to: str, body: str) -> None:
    """Send a WhatsApp text message via Meta Cloud API."""
    if not PHONE_NUMBER_ID or not ACCESS_TOKEN:
        print(f"[whatsapp] WHATSAPP_PHONE_ID or WHATSAPP_TOKEN not set — cannot send to {to}", flush=True)
        return
    full_body = REPLY_PREFIX + body
    # WhatsApp limit is 4096 chars
    if len(full_body) > 4000:
        full_body = full_body[:3997] + "…"
    try:
        httpx.post(
            f"{WHATSAPP_API_URL}/{PHONE_NUMBER_ID}/messages",
            headers={"Authorization": f"Bearer {ACCESS_TOKEN}"},
            json={
                "messaging_product": "whatsapp",
                "to": to,
                "type": "text",
                "text": {"body": full_body},
            },
            timeout=10,
        )
    except Exception as exc:
        print(f"[whatsapp] send failed to {to}: {exc}", flush=True)


def extract_message(payload: dict) -> Optional[dict]:
    """
    Parse a Meta WhatsApp Cloud API webhook payload.
    Returns dict with keys: from, from_name, body, quoted, type, group_id, ts.
    Returns None if payload has no actionable message.
    """
    try:
        entry    = payload["entry"][0]
        changes  = entry["changes"][0]
        value    = changes["value"]
        messages = value.get("messages", [])
        if not messages:
            return None
        msg = messages[0]

        # Sender display name from contacts array
        contacts = value.get("contacts", [])
        from_name = contacts[0]["profile"]["name"] if contacts else ""

        # Group ID — present for group messages
        group_meta = value.get("group_metadata") or msg.get("group_metadata") or {}
        group_id = group_meta.get("id", "direct")

        # Quoted/replied message body
        quoted = ""
        ctx = msg.get("context", {})
        if ctx:
            quoted = ctx.get("body", "")

        return {
            "from":      msg["from"],
            "from_name": from_name,
            "body":      msg.get("text", {}).get("body", ""),
            "quoted":    quoted,
            "type":      msg.get("type", "text"),
            "group_id":  group_id,
            "ts":        int(msg.get("timestamp", 0)),
        }
    except (KeyError, IndexError):
        return None


def resolve_login_by_phone(session, phone: str) -> Optional[str]:
    """
    Find an Odoo user login by WhatsApp phone number (international format, no +).
    Matches on the last 9 digits to handle country-code formatting differences.
    """
    from ai_psrag.odoo_gateway import search_read
    suffix = phone.lstrip("+")[-9:]
    partners = search_read(
        session, "res.partner",
        [["phone", "like", suffix]],
        ["id"], 1,
    )
    if not partners:
        partners = search_read(
            session, "res.partner",
            [["mobile", "like", suffix]],
            ["id"], 1,
        )
    if not partners:
        return None
    users = search_read(
        session, "res.users",
        [["partner_id", "=", partners[0]["id"]], ["active", "=", True]],
        ["login"], 1,
    )
    return users[0]["login"] if users else None