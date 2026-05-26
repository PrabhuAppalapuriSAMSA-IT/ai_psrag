"""
PSRAG Assistant — REST API Server
================================
Exposes the PSRAG Assistant via a FastAPI REST interface.

Endpoints:
  GET  /                       Health check

  POST /api/chat               RAG-only assistant (no Odoo auth required)
  POST /api/stream             Streaming version of /api/chat

  POST /api/auth               Authenticate with Odoo → returns session token
  POST /api/auth/logout        Invalidate session token
  POST /api/odoo/chat          User-aware assistant with live Odoo DB access
                               Auto-detects escalation requests
  POST /api/odoo/stream        Streaming version of /api/odoo/chat
  POST /api/odoo/escalate      Manually trigger live chat handoff to support team

Usage:
    uvicorn ai_psrag.api_server:app --reload --host 0.0.0.0 --port 8000
"""

import os
import re
import uuid
import sys
import json
import threading
import time
from collections import OrderedDict
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query, Request, BackgroundTasks
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

from ai_psrag.agents.odoo_agent import OdooAgent
from ai_psrag.odoo_gateway import authenticate as odoo_authenticate, OdooSession
from ai_psrag.escalation import EscalationService, should_escalate
from ai_psrag.access_guard import AccessGuard
from ai_psrag.config import ODOO_URL, ODOO_DB
from ai_psrag.whatsapp import (
    parse_mention, send_whatsapp, extract_message,
    record_message, build_context_block,
    VERIFY_TOKEN, resolve_login_by_phone,
)

app = FastAPI(
    title="PSRAG Assistant API",
    description="Odoo 19 PSRAG Assistant — RAG + live DB + user access control + live chat escalation.",
    version="3.0.0",
)

# ── Agent cache config ────────────────────────────────────────────
_AGENT_TTL   = 7200   # seconds idle before a slot is evicted
_AGENT_MAX   = 200    # hard cap on total concurrent agent slots
_HISTORY_CAP = 40     # max history entries stored per agent (20 exchanges)


class _AgentSlot:
    """One cached OdooAgent with its own per-user lock and last-used timestamp."""
    __slots__ = ("agent", "lock", "last_used")

    def __init__(self, agent):
        self.agent     = agent
        self.lock      = threading.Lock()
        self.last_used = time.monotonic()


class _AgentCache:
    """Thread-safe LRU + TTL cache for OdooAgent instances.

    Guarantees:
    - Max _AGENT_MAX slots; LRU entry dropped when full.
    - Slots idle longer than _AGENT_TTL are evicted on the next access.
    - get_or_create() is atomic: concurrent calls for the same key never
      create two agents.
    """

    def __init__(self, maxsize: int = _AGENT_MAX, ttl: float = _AGENT_TTL):
        self._slots: OrderedDict[str, _AgentSlot] = OrderedDict()
        self._maxsize = maxsize
        self._ttl     = ttl
        self._mu      = threading.Lock()

    def get_or_create(self, key: str, factory) -> _AgentSlot:
        with self._mu:
            self._evict_stale()
            if key in self._slots:
                slot = self._slots[key]
                slot.last_used = time.monotonic()
                self._slots.move_to_end(key)
                return slot
            if len(self._slots) >= self._maxsize:
                self._slots.popitem(last=False)   # evict LRU
            slot = _AgentSlot(factory())
            self._slots[key] = slot
            return slot

    def remove(self, key: str):
        with self._mu:
            self._slots.pop(key, None)

    def clear(self):
        with self._mu:
            self._slots.clear()

    def size(self) -> int:
        with self._mu:
            return len(self._slots)

    def _evict_stale(self):
        now   = time.monotonic()
        stale = [k for k, v in self._slots.items() if now - v.last_used > self._ttl]
        for k in stale:
            del self._slots[k]


# ── Portal-flag cache (avoids an Odoo round-trip per WhatsApp message) ──
_portal_flag_cache: dict = {}   # login → (is_portal: bool, expiry: float)
_PORTAL_FLAG_TTL = 300          # 5 minutes


def _is_portal_login_cached(session: "OdooSession", login: str) -> bool:
    now   = time.monotonic()
    entry = _portal_flag_cache.get(login)
    if entry and now < entry[1]:
        return entry[0]
    flag = _is_portal_login(session, login)
    _portal_flag_cache[login] = (flag, now + _PORTAL_FLAG_TTL)
    return flag


# ── Globals ──────────────────────────────────────────────────────
# Per-session state: token → {"session", "agent", "history", "escalation"}
_sessions: dict = {}

# Service session authenticated once, used to proxy portal requests
# Credentials come from ODOO_USER / ODOO_PASSWORD in .env
_service_session: Optional[OdooSession] = None
# Shared AccessGuard — rules loaded once from Odoo, reloaded via /api/access_rules/reload
_access_guard: Optional[AccessGuard] = None
# Per-portal-user / WhatsApp agent cache (replaces the old plain dict)
_agent_cache = _AgentCache()


def _is_portal_login(session: OdooSession, login: str) -> bool:
    """Return True if the Odoo user with this login is a portal (or public) user.
    res.users.share is True for all portal/public users in Odoo."""
    try:
        rows = session.odoo.env["res.users"].search_read(
            [["login", "=", login]], ["share"], limit=1
        )
        return bool(rows and rows[0].get("share"))
    except Exception:
        return False


def _get_access_guard() -> AccessGuard:
    global _access_guard
    if _access_guard is None:
        session = _get_service_session()
        _access_guard = AccessGuard(session=session)
    return _access_guard


def _get_service_session() -> Optional[OdooSession]:
    global _service_session
    if _service_session is not None:
        return _service_session
    odoo_user = os.getenv("ODOO_USER", "")
    odoo_pass = os.getenv("ODOO_PASSWORD", "")
    if not (ODOO_URL and ODOO_DB and odoo_user and odoo_pass):
        return None
    try:
        _service_session = odoo_authenticate(ODOO_URL, ODOO_DB, odoo_user, odoo_pass)
    except Exception as exc:
        print(f"[portal] Service account auth failed: {exc}")
        # Don't cache None — allow retry on next request
    return _service_session


# ------------------------------------------------------------------
# Request / Response models
# ------------------------------------------------------------------

class AuthRequest(BaseModel):
    login: str
    password: str

class AuthResponse(BaseModel):
    token: str
    user_login: str
    groups: list

class OdooChatRequest(BaseModel):
    token: str
    question: str

class PortalStreamRequest(BaseModel):
    question: str
    user_login: str
    is_portal: bool = False

class OdooChatResponse(BaseModel):
    answer: str
    user: str
    escalated: bool = False
    escalation: Optional[dict] = None

class EscalateRequest(BaseModel):
    token: str
    topic: Optional[str] = ""

class WaRecordRequest(BaseModel):
    group_id: str = "direct"
    from_name: str = ""
    phone: str
    body: str
    ts: int = 0

class WaProcessRequest(BaseModel):
    question: str
    group_id: str = "direct"
    from_name: str = ""
    phone: str
    body: str = ""
    ts: int = 0


# ------------------------------------------------------------------
# Health
# ------------------------------------------------------------------

@app.get("/")
def root():
    return {"status": "online", "message": "PSRAG Assistant API v3"}


# ------------------------------------------------------------------
# Portal-user-aware streaming endpoint (called by the Odoo module)
# ------------------------------------------------------------------

@app.post("/api/portal/stream")
def portal_stream(req: PortalStreamRequest):
    """
    Stream a response for a portal/internal user identified by their Odoo login.
    The Odoo controller passes the currently logged-in user's login — no password needed
    because Odoo already authenticated them before proxying the request here.
    Uses a shared service session; OdooAgent runs as sudo(portal_uid) so Odoo's
    ir.rule restricts each user to their own data automatically.
    """
    session = _get_service_session()
    if not session:
        raise HTTPException(
            status_code=503,
            detail="Service account not configured. Set ODOO_USER and ODOO_PASSWORD in .env",
        )

    login = req.user_login.strip()
    if not login:
        raise HTTPException(status_code=400, detail="user_login is required")

    portal_login = login if req.is_portal else None

    def _make_agent():
        return OdooAgent(
            session, portal_user_login=portal_login,
            guard=_get_access_guard(), identity=login,
        )

    slot  = _agent_cache.get_or_create(login, _make_agent)
    agent = slot.agent
    print(f"[portal] login={login!r}  portal_uid={agent._portal_uid}  portal_name={agent._portal_name!r}", flush=True)

    # Escalation check — before hitting the LLM
    if should_escalate(req.question):
        history = [{"role": r, "content": c} for r, c in agent._history]
        try:
            svc    = EscalationService(session)
            result = svc.escalate(history, topic=req.question[:80])
            msg = "I've connected you with our support team."
            if result.get("ticket_id"):
                msg += f" Ticket #{result['ticket_id']} has been created"
                if result.get("assigned_agent"):
                    msg += f" and assigned to **{result['assigned_agent']}**"
                msg += "."
            if result.get("summary"):
                msg += f"\n\n**Issue summary shared with the team:**\n{result['summary']}"
            if result.get("channel_url") or result.get("url"):
                url = result.get("channel_url") or result["url"]
                msg += f"\n\nContinue this conversation in [Odoo Discuss]({url})."
        except Exception as exc:
            msg = f"Could not create support ticket: {exc}. Please contact support directly."

        def _esc_generate():
            yield f"data: {json.dumps(msg)}\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(_esc_generate(), media_type="text/event-stream")

    def generate():
        # Acquire the per-agent lock so concurrent requests from the same user
        # are serialized — prevents history corruption and duplicate Ollama calls.
        slot.lock.acquire()
        try:
            for chunk in agent.stream(req.question):
                if chunk:
                    yield f"data: {json.dumps(chunk)}\n\n"
            yield "data: [DONE]\n\n"
            # Cap stored history so memory and disk don't grow unboundedly.
            if len(agent._history) > _HISTORY_CAP:
                agent._history = agent._history[-_HISTORY_CAP:]
        except (BrokenPipeError, ConnectionResetError, GeneratorExit):
            return
        except Exception as exc:
            yield f"data: [ERROR] {exc}\n\n"
            yield "data: [DONE]\n\n"
        finally:
            slot.lock.release()

    return StreamingResponse(generate(), media_type="text/event-stream")


@app.get("/api/portal/history")
def portal_history(user_login: str):
    """Return persisted conversation history for a portal user."""
    from ai_psrag.config import SESSION_PERSIST_DIR
    key  = re.sub(r'[^\w@.-]', '_', user_login.strip())
    path = SESSION_PERSIST_DIR / f"{key}.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text())
        return [{"role": e[0], "content": e[1]} for e in data]
    except Exception:
        return []


def _session_key(login: str) -> str:
    return re.sub(r'[^\w@.-]', '_', login.strip())

def _current_path(login: str) -> Path:
    from ai_psrag.config import SESSION_PERSIST_DIR
    return SESSION_PERSIST_DIR / f"{_session_key(login)}.json"

def _archives_path(login: str) -> Path:
    from ai_psrag.config import SESSION_PERSIST_DIR
    return SESSION_PERSIST_DIR / f"{_session_key(login)}_archives.json"

def _archive_current(login: str):
    """Move the current session to archives (max 5). Clears the active session file."""
    current = _current_path(login)
    if not current.exists():
        return
    try:
        messages = json.loads(current.read_text())
    except Exception:
        return
    if not messages:
        return
    archives_file = _archives_path(login)
    try:
        archives = json.loads(archives_file.read_text()) if archives_file.exists() else []
    except Exception:
        archives = []
    from datetime import datetime
    first_q = next((m[1] for m in messages if m[0] == 'human'), '')
    archives.insert(0, {
        'created_at': datetime.now().isoformat(timespec='seconds'),
        'preview': first_q[:80],
        'messages': messages,
    })
    archives_file.write_text(json.dumps(archives[:5], ensure_ascii=False))
    current.unlink(missing_ok=True)


class NewSessionRequest(BaseModel):
    user_login: str


@app.post("/api/portal/new_session")
def portal_new_session(req: NewSessionRequest):
    """Archive the current session and start a fresh one."""
    login = req.user_login.strip()
    _archive_current(login)
    slot = _agent_cache._slots.get(login)
    if slot:
        slot.agent.reset()
    _agent_cache.remove(login)
    return {"status": "ok"}


@app.get("/api/portal/sessions")
def portal_sessions(user_login: str):
    """Return metadata for up to 5 archived sessions (no messages)."""
    path = _archives_path(user_login)
    if not path.exists():
        return []
    try:
        archives = json.loads(path.read_text())
        return [
            {"id": i, "created_at": a["created_at"], "preview": a["preview"]}
            for i, a in enumerate(archives)
        ]
    except Exception:
        return []


@app.get("/api/portal/session/{session_id}")
def portal_session(session_id: int, user_login: str):
    """Return full messages for a specific archived session."""
    path = _archives_path(user_login)
    if not path.exists():
        raise HTTPException(status_code=404, detail="No archives")
    try:
        archives = json.loads(path.read_text())
        if session_id < 0 or session_id >= len(archives):
            raise HTTPException(status_code=404, detail="Session not found")
        return [{"role": m[0], "content": m[1]} for m in archives[session_id]["messages"]]
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500, detail="Error reading session")


# ------------------------------------------------------------------
# Odoo-authenticated endpoints
# ------------------------------------------------------------------

@app.post("/api/auth", response_model=AuthResponse)
def auth(request: AuthRequest):
    """
    Authenticate with Odoo. Returns a session token to use with /api/odoo/* endpoints.
    The assistant runs as this user — Odoo's own access rules enforce permissions,
    and access_rules.yaml applies additional field-level restrictions on top.
    """
    if not ODOO_URL or not ODOO_DB:
        raise HTTPException(status_code=503, detail="ODOO_URL and ODOO_DB must be set in .env")
    try:
        session = odoo_authenticate(ODOO_URL, ODOO_DB, request.login, request.password)
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Odoo authentication failed: {e}")

    token = str(uuid.uuid4())
    _sessions[token] = {
        "session": session,
        "agent": OdooAgent(session, guard=_get_access_guard(), identity=session.login),
        "history": [],       # conversation history for escalation context
        "escalated": False,
    }
    return {"token": token, "user_login": session.login, "groups": session.groups}


@app.post("/api/auth/logout")
def logout(body: dict):
    token = body.get("token", "")
    _sessions.pop(token, None)
    return {"status": "logged out"}


@app.post("/api/odoo/chat", response_model=OdooChatResponse)
def odoo_chat(request: OdooChatRequest):
    """
    Send a message to the assistant. Conversation history is tracked per session.
    If the message requests human support, escalation is triggered automatically.
    """
    state = _sessions.get(request.token)
    if not state:
        raise HTTPException(status_code=401, detail="Invalid or expired token. Call /api/auth first.")

    session: OdooSession = state["session"]
    agent: OdooAgent = state["agent"]
    history: list = state["history"]

    # Auto-detect escalation request before sending to LLM
    if should_escalate(request.question):
        result = _do_escalate(state, topic=request.question[:80])
        answer = "I've connected you with our support team."
        if result.get("ticket_id"):
            answer += " Ticket #%d has been created" % result["ticket_id"]
            if result.get("assigned_agent"):
                answer += " and assigned to %s" % result["assigned_agent"]
            answer += "."
        return OdooChatResponse(
            answer=answer,
            user=session.login,
            escalated=True,
            escalation=result,
        )

    # Normal chat
    try:
        answer = agent.ask(request.question)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    # Track history for potential later escalation
    history.append({"role": "user", "content": request.question})
    history.append({"role": "assistant", "content": answer})

    return OdooChatResponse(answer=answer, user=session.login)


@app.post("/api/odoo/stream")
def odoo_stream(request: OdooChatRequest):
    state = _sessions.get(request.token)
    if not state:
        raise HTTPException(status_code=401, detail="Invalid or expired token. Call /api/auth first.")

    session: OdooSession = state["session"]
    agent: OdooAgent = state["agent"]
    history: list = state["history"]

    # Buffer to capture for history
    collected = []

    def generate():
        try:
            for chunk in agent.stream(request.question):
                collected.append(chunk)
                yield f"data: {json.dumps(chunk)}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            yield f"data: [ERROR] {e}\n\n"
        finally:
            # Persist to history after stream completes
            history.append({"role": "user", "content": request.question})
            history.append({"role": "assistant", "content": "".join(collected)})

    return StreamingResponse(generate(), media_type="text/event-stream")


@app.post("/api/odoo/escalate")
def odoo_escalate(request: EscalateRequest):
    """
    Manually escalate the current conversation to a human support agent.
    Creates an Odoo mail.channel with full conversation history.
    """
    state = _sessions.get(request.token)
    if not state:
        raise HTTPException(status_code=401, detail="Invalid or expired token. Call /api/auth first.")

    result = _do_escalate(state, topic=request.topic)
    return {"escalated": True, **result}


# ------------------------------------------------------------------
# WhatsApp webhook endpoints
# ------------------------------------------------------------------

@app.get("/api/whatsapp/webhook")
def whatsapp_verify(
    hub_mode:         str = Query(None, alias="hub.mode"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
    hub_challenge:    str = Query(None, alias="hub.challenge"),
):
    """Meta webhook verification handshake."""
    if hub_mode == "subscribe" and hub_verify_token == VERIFY_TOKEN:
        return int(hub_challenge)
    raise HTTPException(status_code=403, detail="Webhook verification failed")


@app.post("/api/whatsapp/webhook")
async def whatsapp_webhook(req: Request, background: BackgroundTasks):
    """
    Receive WhatsApp messages from Meta Cloud API.
    Only acts on messages that mention @psragent.
    Processing runs in the background so Meta's 20s timeout is never hit.
    """
    payload = await req.json()
    background.add_task(_handle_whatsapp_message, payload)
    return {"status": "accepted"}


def _handle_whatsapp_message(payload: dict):
    msg = extract_message(payload)
    if not msg or msg["type"] != "text":
        return

    phone    = msg["from"]
    body     = msg["body"]
    name     = msg.get("from_name") or phone
    group_id = msg.get("group_id", "direct")
    ts       = msg.get("ts", 0)

    # Always record the message to the group buffer (even without @mention)
    record_message(group_id, name, phone, body, ts)

    query = parse_mention(body)
    if not query:
        return

    print(f"[whatsapp] @psragent from {name} ({phone}): {query!r}", flush=True)

    session = _get_service_session()
    if not session:
        send_whatsapp(phone, "Service temporarily unavailable. Please try again later.")
        return

    user_login = resolve_login_by_phone(session, phone)
    if not user_login:
        send_whatsapp(
            phone,
            "Your WhatsApp number is not linked to an account. "
            "Please contact your administrator to register your number.",
        )
        return

    is_portal = _is_portal_login_cached(session, user_login)
    print(f"[whatsapp] resolved login={user_login!r} portal={is_portal}", flush=True)

    wa_key = f"wa:{user_login}"

    def _make_wa_agent():
        if is_portal:
            return OdooAgent(
                session, portal_user_login=user_login,
                guard=_get_access_guard(), identity=wa_key,
            )
        return OdooAgent(
            session, wa_mode=True, guard=_get_access_guard(), identity=wa_key,
        )

    slot  = _agent_cache.get_or_create(wa_key, _make_wa_agent)
    agent = slot.agent

    # Prepend the group context window to the query
    ctx_block = build_context_block(group_id)
    full_query = f"{ctx_block}\n\n{query}" if ctx_block else query

    try:
        answer = agent.ask(full_query)
        send_whatsapp(phone, answer)
    except Exception as exc:
        print(f"[whatsapp] agent error for {user_login}: {exc}", flush=True)
        send_whatsapp(phone, "Something went wrong processing your request. Please try again.")


# ------------------------------------------------------------------
# WhatsApp — Odoo-native integration endpoints
# ------------------------------------------------------------------

@app.post("/api/whatsapp/record")
def whatsapp_record(req: WaRecordRequest):
    """
    Record a single group message to the in-memory context buffer.
    Called by the Odoo module for EVERY incoming WA message (not just @mentions)
    so the agent has a rolling view of the group conversation.
    Fire-and-forget — Odoo does not need to wait for a response.
    """
    record_message(req.group_id, req.from_name, req.phone, req.body, req.ts)
    return {"status": "ok"}


@app.post("/api/whatsapp/process")
def whatsapp_process(req: WaProcessRequest):
    """
    Handle an @psragent mention from the Odoo WhatsApp module.
    Records the message, resolves the sender, builds the context window,
    runs the WA-mode agent, and returns the plain-text answer.
    """
    record_message(req.group_id, req.from_name, req.phone, req.body or req.question, req.ts)

    session = _get_service_session()
    if not session:
        return {"answer": "Service temporarily unavailable. Please try again later."}

    user_login = resolve_login_by_phone(session, req.phone) if req.phone else None
    if not user_login:
        return {
            "answer": (
                "Your WhatsApp number is not linked to an Odoo account. "
                "Please contact your administrator to register your number."
            )
        }

    wa_key = f"wa:{user_login}"

    def _make_wa_process_agent():
        return OdooAgent(
            session, wa_mode=True, guard=_get_access_guard(), identity=wa_key,
        )

    slot  = _agent_cache.get_or_create(wa_key, _make_wa_process_agent)
    agent = slot.agent

    ctx_block  = build_context_block(req.group_id)
    full_query = f"{ctx_block}\n\n{req.question}" if ctx_block else req.question

    with slot.lock:
        try:
            answer = agent.ask(full_query)
            if len(agent._history) > _HISTORY_CAP:
                agent._history = agent._history[-_HISTORY_CAP:]
            return {"answer": answer}
        except Exception as exc:
            print(f"[whatsapp/process] agent error for {user_login}: {exc}", flush=True)
            return {"answer": "Something went wrong processing your request. Please try again."}


# ------------------------------------------------------------------
# Access rules management
# ------------------------------------------------------------------

@app.post("/api/access_rules/reload")
def reload_access_rules():
    """
    Reload field visibility rules from Odoo into the shared AccessGuard.
    Call this after changing rules in Settings > Technical > PSRAG AI > Field Visibility Rules.
    All cached agents are dropped so they pick up the new rules on next request.
    """
    global _access_guard
    session = _get_service_session()
    if not session:
        raise HTTPException(status_code=503, detail="Service account not configured.")
    _access_guard = AccessGuard(session=session)
    _agent_cache.clear()
    _portal_flag_cache.clear()
    return {"status": "reloaded", "models": list(_access_guard._cfg.keys())}


# ------------------------------------------------------------------
# Internal helpers
# ------------------------------------------------------------------

def _do_escalate(state: dict, topic: str = "") -> dict:
    """Create a support channel and post the full conversation history."""
    session: OdooSession = state["session"]
    history: list = state["history"]
    state["escalated"] = True

    try:
        svc = EscalationService(session)
        return svc.escalate(history, topic=topic)
    except Exception as e:
        return {"error": str(e), "channel_id": None}