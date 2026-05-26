"""
OdooAgent — User-aware assistant with live Odoo DB access
=========================================================
Combines RAG knowledge (ChromaDB) with live Odoo CRUD via JSON-RPC.

Access control is double-gated:
  1. AccessGuard (access_rules.yaml) — checked before calling Odoo
  2. Odoo ORM (ir.model.access + ir.rule) — enforced during the RPC call

Field filtering is applied to all read results and write values.
"""

import re
import ast
import json
from pathlib import Path
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from ai_psrag.agents.base import BaseAgent
from ai_psrag.odoo_gateway import (
    OdooSession, search_read, resolve_user_uid,
    read, write, create, unlink, get_fields, execute_sql, execute_method,
)
from ai_psrag.access_guard import AccessGuard
from ai_psrag.prompt.portal_system_prompt import PORTAL_SYSTEM_PROMPT
from ai_psrag.prompt.bakend_system_prompt import SYSTEM_PROMPT
from ai_psrag.prompt.whatsapp_system_prompt import WHATSAPP_SYSTEM_PROMPT

class OdooAgent(BaseAgent):
    def __init__(self, session: OdooSession, verbose: bool = False,
                 portal_user_login: str = None, guard: AccessGuard = None,
                 wa_mode: bool = False, identity: str = None):
        """
        portal_user_login: email of the Odoo user whose access to mimic.
          - If provided: agent resolves their uid and runs knowledge.article queries
            as that user via sudo — Odoo's ir.rule applies exactly as if they logged in.
          - If None: runs as the session user (internal/admin access).
        guard: shared AccessGuard instance (loaded from Odoo). If None, creates one
          from the session (no rules = unrestricted).
        wa_mode: True for WhatsApp service group agents — uses WHATSAPP_SYSTEM_PROMPT
          and runs with full internal access (no portal restrictions).
        """
        super().__init__(verbose=verbose)
        self.session  = session
        self.wa_mode  = wa_mode
        self.guard    = guard if guard is not None else AccessGuard(session)
        self._portal_user_login = portal_user_login  # set even when uid resolution fails
        self._portal_uid        = None
        self._portal_partner_id = None
        self._portal_name       = None
        if portal_user_login:
            import logging as _log
            _logger = _log.getLogger(__name__)
            try:
                self._portal_uid = resolve_user_uid(session, portal_user_login)
                if self._portal_uid:
                    # Use the service session (no sudo) to read user's name/partner
                    # — avoids ir.rule issues when sudo(portal_uid) itself is restricted.
                    info = search_read(
                        session, 'res.users',
                        [['id', '=', self._portal_uid]],
                        ['partner_id', 'name'], 1,
                    )
                    if info:
                        self._portal_partner_id = info[0]['partner_id'][0]
                        self._portal_name       = info[0]['name']
                else:
                    _logger.warning("OdooAgent: could not resolve uid for portal user %r", portal_user_login)
            except Exception as exc:
                _logger.warning("OdooAgent: portal user resolution failed for %r: %s", portal_user_login, exc)
        # Persistent conversation history — grows across ask() calls
        self._history: list = []
        # Each user needs their own history file. Priority:
        #   1. identity (actual browser login passed by API)
        #   2. portal_user_login (portal user's email)
        #   3. session.login (fallback — service account, shared — avoid)
        persist_login = identity or portal_user_login or session.login
        self._persist_key = re.sub(r'[^\w@.-]', '_', persist_login)
        self._load_history()
        # Installed module snapshot — fetched once at init, injected into every prompt.
        # Portal agents skip this; they don't need config-level awareness.
        self._installed_modules_block = "" if self._is_portal() else self._fetch_installed_modules()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def _article_context(self, question: str) -> str:
        """
        Fetch semantically relevant knowledge articles and validate each against
        Odoo's live ir.rule for the requesting user.

        When portal_user_login was provided at construction, the validation call
        runs as that user's uid via sudo — Odoo applies exactly the same ir.rule
        as if that user logged in. No manual domain logic needed.

        When no portal_user_login: runs as the agent session user (internal access).
        """
        from ai_psrag.config import ARTICLES_SEARCH_ENABLED, ARTICLES_MAX_RESULTS
        if not ARTICLES_SEARCH_ENABLED:
            return ""

        candidates = self.fetch_article_candidates(question)
        if not candidates:
            return ""

        candidate_ids = [
            d.metadata['article_id'] for d in candidates
            if 'article_id' in d.metadata
        ]
        if not candidate_ids:
            return ""

        try:
            allowed = search_read(
                self.session,
                'knowledge.article',
                [['id', 'in', candidate_ids]],
                ['id', 'name'],
                limit=ARTICLES_MAX_RESULTS * 3,
            )
            allowed_ids = {r['id'] for r in allowed}
        except Exception:
            # Fallback: keep only portal-visible articles from ChromaDB metadata
            allowed_ids = {
                d.metadata['article_id'] for d in candidates
                if d.metadata.get('visibility') == 'portal'
            }

        # Preserve original semantic ranking, trim to max
        filtered = [
            d for d in candidates
            if d.metadata.get('article_id') in allowed_ids
        ][:ARTICLES_MAX_RESULTS]

        if not filtered:
            return ""

        parts = ["=== Knowledge Articles ==="]
        for doc in filtered:
            name = doc.metadata.get("name", "Article")
            parts.append(f"[{name}]\n{doc.page_content}")
        return "\n\n".join(parts)

    # Keywords that signal a technical/code question — only these get codebase RAG
    _CODE_KW = frozenset({
        'module', 'addon', 'python', 'javascript', 'xml', 'view', 'inherit',
        'override', 'function', 'method', 'class', 'compute', 'onchange',
        'constraint', 'controller', 'route', 'qweb', 'owl', 'migration',
        'manifest', 'ir.model', 'customize', 'code', 'grep', 'file',
    })

    def _needs_code_ctx(self, question: str) -> bool:
        q = question.lower()
        return any(kw in q for kw in self._CODE_KW)

    def _build_context(self, question: str) -> str:
        import concurrent.futures
        parts = []

        # Run article and code searches in parallel; skip code RAG for functional questions
        needs_code = not self._is_portal() and self._needs_code_ctx(question)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            art_fut  = pool.submit(self._article_context, question)
            code_fut = pool.submit(self.retrieve_context, question) if needs_code else None

            article_ctx = art_fut.result()
            if article_ctx:
                parts.append(article_ctx)

            if code_fut:
                code_docs = code_fut.result()
                if code_docs:
                    parts.append("=== Codebase Context ===")
                    parts.extend(
                        f"--- {d.metadata.get('source','?')} ---\n{d.page_content}"
                        for d in code_docs
                    )

        return "\n\n".join(parts) if parts else "No context available."

    def _is_portal(self) -> bool:
        return self._portal_uid is not None or bool(self._portal_user_login)

    def _fetch_installed_modules(self) -> str:
        """Return a compact installed-app block for injection into the system prompt.
        Queries ir.module.module once at agent init — no per-message overhead."""
        try:
            rows = search_read(
                self.session,
                'ir.module.module',
                [['state', '=', 'installed'], ['application', '=', True]],
                ['name', 'shortdesc'],
                limit=300,
            )
        except Exception:
            return ""
        if not rows:
            return ""

        # Group by functional area using module name prefix
        _GROUPS = {
            'Accounting & Finance': ('account',),
            'Sales':                ('sale', 'crm', 'loyalty'),
            'Purchase':             ('purchase',),
            'Inventory & Warehouse':('stock', 'inventory'),
            'Manufacturing':        ('mrp', 'quality', 'maintenance'),
            'HR & Payroll':         ('hr', 'payroll', 'fleet', 'lunch', 'timesheet'),
            'Projects & Field Svc': ('project', 'helpdesk', 'field_service'),
            'Website & eCommerce':  ('website', 'payment', 'mass_mailing'),
            'Other':                (),
        }

        buckets = {g: [] for g in _GROUPS}
        for r in sorted(rows, key=lambda x: x['name']):
            name = r['name']
            placed = False
            for group, prefixes in _GROUPS.items():
                if group == 'Other':
                    continue
                if any(name.startswith(p) for p in prefixes):
                    buckets[group].append(name)
                    placed = True
                    break
            if not placed:
                buckets['Other'].append(name)

        lines = ["=== Installed Odoo apps ==="]
        for group, mods in buckets.items():
            if mods:
                lines.append(f"  {group}: {', '.join(mods)}")
        lines.append(
            "Use this list to understand which features exist in this instance. "
            "If a module is not listed, that feature is not installed — say so instead of guessing."
        )
        return "\n".join(lines)

    _TAG_RE      = re.compile(r'<ODOO_\w+\s[^/]*/>', re.DOTALL)
    _FAKE_XML_RE = re.compile(r'<record\b[^>]*>.*?</record>', re.DOTALL | re.IGNORECASE)
    _THINK_RE    = re.compile(r'<think>.*?</think>', re.DOTALL | re.IGNORECASE)
    _MAX_LOOPS   = 6  # safety cap — prevents infinite tool loops

    def _strip_think(self, text: str) -> str:
        """Remove Qwen3 chain-of-thought blocks before processing."""
        return self._THINK_RE.sub('', text).strip()

    def _has_tool_tags(self, text: str) -> bool:
        return bool(self._TAG_RE.search(text))

    def _looks_like_fabricated_data(self, text: str) -> bool:
        """Return True if the response contains data or code that should have come from a tool call."""
        has_placeholder = bool(re.search(
            r'(john doe|jane smith|example\.com|@example\.|Max Mustermann|test@)',
            text, re.IGNORECASE,
        ))
        has_data_table = bool(re.search(r'\|.+\|.+\|', text)) and bool(re.search(r'\|\s*\d+\s*\|', text))
        has_code_block = bool(re.search(r'```\s*(sql|python|json|xml|yaml)', text, re.IGNORECASE))
        # Model claims to have created/found a record but no tool tag was used
        has_fake_action = bool(re.search(
            r'(successfully created|has been created|ticket.*\bcreated\b|order.*\bcreated\b'
            r'|record.*\bcreated\b|created.*successfully|i have created|i\'ve created)',
            text, re.IGNORECASE,
        ))
        return has_placeholder or has_data_table or has_code_block or has_fake_action

    def _strip_fake_xml(self, text: str) -> str:
        """Remove any <record>...</record> blocks the model may hallucinate."""
        cleaned = self._FAKE_XML_RE.sub(
            '\n[Data was not fetched from the database — please ask me to look it up for you.]\n',
            text,
        )
        return cleaned if cleaned != text else text

    _MAX_HALLUCINATION_CORRECTIONS = 3

    def _run_agentic_loop(self, messages: list, invoke_vars: dict) -> str:
        """
        Multi-turn tool execution loop.
        Each iteration: LLM generates → execute ALL tool tags → feed results back → repeat.
        Stops when the response has no tool tags or _MAX_LOOPS is reached.
        """
        from langchain_core.messages import HumanMessage, AIMessage

        history      = list(messages)
        corrections  = 0   # number of hallucination corrections issued so far

        for loop_i in range(self._MAX_LOOPS):
            prompt  = ChatPromptTemplate.from_messages(history)
            raw     = (prompt | self.llm | StrOutputParser()).invoke(invoke_vars)
            raw     = self._strip_think(raw)   # strip Qwen3 <think>...</think> blocks

            print(f"[agent loop={loop_i}] raw LLM output:\n{raw}\n---", flush=True)

            if not self._has_tool_tags(raw):
                if self._looks_like_fabricated_data(raw) and corrections < self._MAX_HALLUCINATION_CORRECTIONS:
                    corrections += 1
                    print(f"[agent] hallucination detected (correction {corrections}/{self._MAX_HALLUCINATION_CORRECTIONS})", flush=True)
                    history.append(AIMessage(content=raw))
                    history.append(HumanMessage(
                        content=(
                            "[SYSTEM: STOP. You fabricated data, wrote a code block, or claimed to create/find "
                            "a record without using a tool tag. This is NEVER allowed.\n"
                            "RULES:\n"
                            "- NEVER output ```json, ```xml, ```python, ```sql or any code block.\n"
                            "- NEVER say 'successfully created', 'has been created', or similar without "
                            "a real [Created: ...] result from a tool.\n"
                            "- NEVER invent IDs, names, emails, or any field values.\n"
                            "- To create a record you MUST emit ODOO_CREATE — nothing else counts.\n"
                            "- To find a partner ID first emit ODOO_SEARCH, then ODOO_CREATE.\n"
                            "Emit ONE tool tag now and NOTHING else. Examples:\n"
                            "  <ODOO_SEARCH model=\"res.partner\" domain=\"[['email','=','x@y.com']]\" "
                            "fields=\"['id','name']\" limit=\"5\"/>\n"
                            "  <ODOO_CREATE model=\"helpdesk.ticket\" values=\"{'name':'Subject',"
                            "'description':'...','partner_id':ID}\"/>\n"
                            "Only the tag. No text before or after it.]"
                        )
                    ))
                    continue
                if corrections >= self._MAX_HALLUCINATION_CORRECTIONS:
                    return "I was unable to fetch the data from Odoo. Please rephrase your question or try again."
                return self._strip_fake_xml(raw)

            # Execute ALL tool tags in this response in one pass
            executed = self._execute_tools(raw)

            print(f"[agent loop={loop_i}] after tool execution:\n{executed}\n---", flush=True)

            history.append(AIMessage(content=executed))
            history.append(HumanMessage(
                content=(
                    "[Tool results shown above. "
                    "Do you have ALL the information needed to fully answer the question? "
                    "— If YES: write your final reply now. Use plain sentences or a simple "
                    "formatted list. Never show raw field names, JSON brackets, or technical "
                    "syntax. If a tool returned an error or no records, say so honestly. "
                    "Do NOT invent or guess any data. "
                    "— If NO: emit the next tool tag to fetch what is still missing. "
                    "Only one tag at a time. Do not repeat a tag you already ran.]"
                )
            ))

        # Hit loop cap — execute any remaining tags and return
        return self._execute_tools(raw)

    def reset(self):
        """Clear conversation history and wipe persisted file."""
        self._history.clear()
        self._persist_file().unlink(missing_ok=True)

    def _build_sys_prompt(self) -> str:
        """Build the full system prompt for the current agent configuration."""
        if self.wa_mode:
            sys_prompt = WHATSAPP_SYSTEM_PROMPT
        elif self._is_portal():
            sys_prompt = PORTAL_SYSTEM_PROMPT
        else:
            sys_prompt = SYSTEM_PROMPT

        if not self._is_portal():
            if self._installed_modules_block:
                sys_prompt = sys_prompt + "\n\n" + self._installed_modules_block
            from ai_psrag.config import ODOO_URL
            odoo_base = ODOO_URL.rstrip('/')
            sys_prompt = sys_prompt + (
                f"\n\nOdoo base URL: {odoo_base}\n"
                f"After creating or finding any record, ALWAYS include a direct link:\n"
                f"  {odoo_base}/web#model=MODEL_NAME&id=RECORD_ID&view_type=form\n"
                f"Examples:\n"
                f"  Helpdesk ticket 42 → {odoo_base}/web#model=helpdesk.ticket&id=42&view_type=form\n"
                f"  Sale order 15 → {odoo_base}/web#model=sale.order&id=15&view_type=form\n"
                f"  Partner 7 → {odoo_base}/web#model=res.partner&id=7&view_type=form\n"
                f"Use the real ID returned by the tool — never invent an ID."
            )

        if self._is_portal():
            if self._portal_uid:
                identity = (
                    f"{self._portal_name} (partner_id={self._portal_partner_id})"
                    if self._portal_name else self._portal_user_login
                )
                from ai_psrag.whatsapp import portal_url_table
                sys_prompt = sys_prompt + (
                    f"\n\nCurrent portal user: {identity}. "
                    f"All records created or accessed MUST belong to this user.\n\n"
                    f"When presenting any record, always include its portal link:\n"
                    + portal_url_table()
                )
            else:
                sys_prompt = sys_prompt + (
                    f"\n\nNote: user identity could not be confirmed ({self._portal_user_login}). "
                    f"Answer from knowledge. Do not attempt live data operations."
                )
        return sys_prompt

    def ask(self, question: str) -> str:
        context     = self._build_context(question)
        sys_prompt  = self._build_sys_prompt()
        invoke_vars = {"context": context}
        if not self._is_portal():
            invoke_vars["user_login"] = self.session.login

        from langchain_core.messages import HumanMessage, AIMessage as _AIMsg
        recent = self._history[-self._HISTORY_TURNS:]
        messages = [("system", sys_prompt)]
        for role, content in recent:
            messages.append(HumanMessage(content=content) if role == "human" else _AIMsg(content=content))
        messages.append(HumanMessage(content=question))

        answer = self._run_agentic_loop(messages, invoke_vars)

        self._history.append(("human",     question))
        self._history.append(("assistant", answer))
        self._persist()

        return answer

    # Number of history turns (human+assistant pairs) sent to the LLM.
    # Full history is still persisted to disk and shown in the UI.
    _HISTORY_TURNS = 16   # 8 pairs × 2 = last 8 back-and-forth exchanges

    # Characters to buffer before deciding: tool call or knowledge answer?
    _STREAM_PROBE = 40

    def stream(self, question: str):
        """
        True streaming: yields tokens as the LLM generates them for knowledge
        answers. Falls back to the agentic loop (single yield) for tool calls.

        This means:
          - Functional questions (no tools): user sees text appear immediately.
          - Tool questions (search/create/etc.): short pause, then full answer.
        """
        from langchain_core.messages import HumanMessage, AIMessage as _AIMsg
        from langchain_core.output_parsers import StrOutputParser

        context    = self._build_context(question)
        sys_prompt = self._build_sys_prompt()
        invoke_vars = {"context": context}
        if not self._is_portal():
            invoke_vars["user_login"] = self.session.login

        recent = self._history[-self._HISTORY_TURNS:]
        messages = [("system", sys_prompt)]
        for role, content in recent:
            messages.append(HumanMessage(content=content) if role == "human" else _AIMsg(content=content))
        messages.append(HumanMessage(content=question))

        from langchain_core.prompts import ChatPromptTemplate
        prompt    = ChatPromptTemplate.from_messages(messages)
        chain     = prompt | self.llm | StrOutputParser()

        buf      = ""
        decided  = False
        is_tool  = False
        gen      = chain.stream(invoke_vars)

        try:
            for token in gen:
                token = self._strip_think(token)
                if not token:
                    continue
                buf += token

                if not decided and len(buf) >= self._STREAM_PROBE:
                    decided = True
                    is_tool = bool(re.search(r'<(ODOO_|FILE_)', buf))
                    if not is_tool:
                        yield buf          # flush buffered tokens to user
                elif decided and not is_tool:
                    yield token            # stream remaining tokens live
                elif decided and is_tool:
                    break                  # stop streaming; run agentic loop
        except (BrokenPipeError, ConnectionResetError, GeneratorExit):
            return

        if not decided:
            # Response was shorter than probe length
            is_tool = bool(re.search(r'<(ODOO_|FILE_)', buf))
            if not is_tool:
                yield buf

        if is_tool:
            # Run full agentic loop — re-invokes LLM from scratch (buf was the tool tag start)
            answer = self._run_agentic_loop(messages, invoke_vars)
            yield answer
        else:
            # Drain remaining tokens from the generator
            for token in gen:
                token = self._strip_think(token)
                if token:
                    buf += token
                    yield token
            answer = buf

        self._history.append(("human",     question))
        self._history.append(("assistant", answer))
        self._persist()

    # ------------------------------------------------------------------
    # Session persistence
    # ------------------------------------------------------------------

    def _persist_file(self) -> Path:
        from ai_psrag.config import SESSION_PERSIST_DIR
        SESSION_PERSIST_DIR.mkdir(parents=True, exist_ok=True)
        return SESSION_PERSIST_DIR / f"{self._persist_key}.json"

    _HISTORY_CAP = 40   # max entries kept in memory and on disk (20 exchanges)

    def _persist(self):
        if len(self._history) > self._HISTORY_CAP:
            self._history = self._history[-self._HISTORY_CAP:]
        try:
            self._persist_file().write_text(
                json.dumps([[e[0], e[1]] for e in self._history], ensure_ascii=False)
            )
        except Exception:
            pass

    def _load_history(self):
        try:
            path = self._persist_file()
            if path.exists():
                self._history = [tuple(e) for e in json.loads(path.read_text())]
        except Exception:
            self._history = []

    # ------------------------------------------------------------------
    # Tool execution — parses <ODOO_*> tags and replaces with results
    # ------------------------------------------------------------------

    def _dispatch_tool(self, tag_name: str, attrs: str) -> str:
        """Route a single parsed tool tag to its handler. Called concurrently."""
        _DENY = "\n[Not available: direct SQL/field access is not permitted for portal users.]"
        try:
            if self._is_portal():
                return {
                    'ODOO_SEARCH': lambda: self._portal_search(attrs),
                    'ODOO_READ':   lambda: self._portal_read(attrs),
                    'ODOO_WRITE':  lambda: self._portal_write(attrs),
                    'ODOO_CREATE': lambda: self._portal_create(attrs),
                    'ODOO_DELETE': lambda: self._portal_delete(attrs),
                    'ODOO_CALL':   lambda: self._call(attrs, user_uid=self._portal_uid),
                    'ODOO_EXPORT': lambda: self._portal_export(attrs),
                    'ODOO_FIELDS': lambda: _DENY,
                    'ODOO_SQL':    lambda: _DENY,
                }.get(tag_name, lambda: f"\n[Unknown tool: {tag_name}]")()
            return {
                'ODOO_SEARCH': lambda: self._search(attrs),
                'ODOO_READ':   lambda: self._read(attrs),
                'ODOO_WRITE':  lambda: self._write(attrs),
                'ODOO_CREATE': lambda: self._create(attrs),
                'ODOO_DELETE': lambda: self._delete(attrs),
                'ODOO_CALL':   lambda: self._call(attrs),
                'ODOO_FIELDS': lambda: self._fields(attrs),
                'ODOO_SQL':    lambda: self._sql(attrs),
                'ODOO_EXPORT': lambda: self._portal_export(attrs),
                'FILE_GREP':   lambda: self._file_grep(attrs),
                'FILE_FIND':   lambda: self._file_find(attrs),
                'FILE_READ':   lambda: self._file_read(attrs),
            }.get(tag_name, lambda: f"\n[Unknown tool: {tag_name}]")()
        except Exception as exc:
            return f"\n[Tool error ({tag_name}): {exc}]"

    def _execute_tools(self, response: str) -> str:
        """Execute all tool tags found in response — dispatched concurrently."""
        import concurrent.futures

        tag_re  = re.compile(r'<(ODOO_\w+|FILE_\w+)\s+([^/]*)/>', re.DOTALL)
        matches = list(tag_re.finditer(response))
        if not matches:
            return response

        def _run(m):
            return m.start(), m.end(), self._dispatch_tool(m.group(1), m.group(2))

        with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(matches), 4)) as pool:
            replacements = sorted(pool.map(_run, matches), key=lambda x: x[0])

        # Rebuild back-to-front so earlier indices stay valid
        for start, end, result in reversed(replacements):
            response = response[:start] + result + response[end:]

        return response

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _attrs(self, s: str) -> dict:
        """Parse XML-style attribute string into a dict of strings."""
        return dict(re.findall(r'(\w+)="([^"]*)"', s))

    def _eval(self, s: str):
        """Safely evaluate a Python literal (list, dict, int, etc.)."""
        try:
            return ast.literal_eval(s)
        except Exception:
            return s

    def _fmt(self, records: list, model: str) -> str:
        if not records:
            return "\n[No records found]"
        filtered = [self.guard.filter_record(model, r) for r in records]
        return f"\n[Result: {model}]\n{json.dumps(filtered, ensure_ascii=False, default=str)}"

    # ------------------------------------------------------------------
    # Individual tool handlers
    # ------------------------------------------------------------------

    def _call(self, s: str, user_uid: int = None) -> str:
        """ODOO_CALL — execute any public Odoo method via JSON-RPC."""
        a      = self._attrs(s)
        model  = a.get('model', '')
        method = a.get('method', '')
        ids    = self._eval(a.get('ids', 'None'))
        args   = self._eval(a.get('args', 'None'))
        kwargs = self._eval(a.get('kwargs', 'None'))

        if not model or not method:
            return "\n[ODOO_CALL error: model and method are required]"

        ids    = ids    if isinstance(ids, list)  else None
        args   = args   if isinstance(args, list)  else None
        kwargs = kwargs if isinstance(kwargs, dict) else None

        try:
            result = execute_method(
                self.session, model, method,
                ids=ids, args=args, kwargs=kwargs,
                user_uid=user_uid,
            )
            # Format the result readably
            if result is None or result is True or result is False:
                return f"\n[{model}.{method}() → {result}]"
            if isinstance(result, (int, str, float)):
                return f"\n[{model}.{method}() → {result}]"
            if isinstance(result, list):
                if not result:
                    return f"\n[{model}.{method}() → empty result]"
                if isinstance(result[0], dict):
                    lines = [f"\n[{model}.{method}() → {len(result)} record(s)]"]
                    for r in result[:20]:
                        lines.append("  " + "  |  ".join(f"{k}: {v}" for k, v in r.items()))
                    return "\n".join(lines)
                return f"\n[{model}.{method}() → {result}]"
            if isinstance(result, dict):
                # Odoo action dict — summarise it
                rtype = result.get('type', '')
                name  = result.get('name', '')
                return f"\n[{model}.{method}() → action '{name}' ({rtype})]"
            return f"\n[{model}.{method}() → {result}]"
        except ValueError as e:
            return f"\n[ODOO_CALL blocked: {e}]"
        except Exception as e:
            return f"\n[Odoo error: {e}]"

    # Partner field per model — used to scope queries to the portal user's own records.
    # sudo() is unavailable via JSON-RPC, so we scope via domain instead.
    _PARTNER_FIELD = {
        'sale.order':        'partner_id',
        'sale.order.line':   'order_id.partner_id',
        'account.move':      'partner_id',
        'account.move.line': 'move_id.partner_id',
        'account.payment':   'partner_id',
        'purchase.order':    'partner_id',
        'helpdesk.ticket':   'partner_id',
        'project.task':      'partner_id',
        'stock.picking':     'partner_id',
        'crm.lead':          'partner_id',
        'res.partner':       'id',
    }

    def _scope_domain(self, model: str, domain: list) -> list:
        """Append partner filter so the service account only returns the portal user's records."""
        if not self._portal_partner_id:
            return domain
        field = self._PARTNER_FIELD.get(model)
        if not field:
            return domain  # public/catalog model, no scoping needed
        return list(domain) + [(field, '=', self._portal_partner_id)]

    def _portal_search(self, s: str) -> str:
        """ODOO_SEARCH for portal users — service account + partner domain scoping."""
        a = self._attrs(s)
        model  = a.get('model', '')
        domain = self._eval(a.get('domain', '[]'))
        fields = self._eval(a.get('fields', '[]'))
        limit  = int(a.get('limit', 20))
        try:
            records = search_read(
                self.session, model, self._scope_domain(model, domain), fields, limit,
            )
            return self._fmt(records, model)
        except Exception as e:
            return f"\n[Odoo error: {e}]"

    def _portal_read(self, s: str) -> str:
        """ODOO_READ for portal users — service account + ownership check via domain."""
        a = self._attrs(s)
        model     = a.get('model', '')
        record_id = int(a.get('id', 0))
        fields    = self._eval(a.get('fields', '[]'))
        try:
            domain = self._scope_domain(model, [['id', '=', record_id]])
            records = search_read(self.session, model, domain, fields, 1)
            if not records:
                return f"\n[Not found or not accessible: {model} id={record_id}]"
            return self._fmt(records, model)
        except Exception as e:
            return f"\n[Odoo error: {e}]"

    def _portal_write(self, s: str) -> str:
        """ODOO_WRITE for portal users — verifies ownership via domain before writing."""
        a         = self._attrs(s)
        model     = a.get('model', '')
        record_id = int(a.get('id', 0))
        values    = self._eval(a.get('values', '{}'))
        try:
            # Ownership check: record must belong to the portal user
            owned = search_read(
                self.session, model, self._scope_domain(model, [['id', '=', record_id]]), ['id'], 1,
            )
            if not owned:
                return f"\n[Refused: {model} id={record_id} does not belong to your account.]"
            # Strip purely computed fields
            _COMPUTED = {'id', 'create_uid', 'write_uid', 'create_date', 'write_date',
                         'amount_total', 'amount_untaxed', 'amount_tax'}
            values = {k: v for k, v in values.items() if k not in _COMPUTED}
            write(self.session, model, [record_id], values)
            return f"\n[Written: {model} id={record_id}]"
        except Exception as e:
            return f"\n[Odoo denied: {e}]"

    # Models where partner_id must always be the portal user's own partner
    _PARTNER_LOCKED_MODELS = {
        'sale.order', 'purchase.order', 'account.move',
        'helpdesk.ticket', 'project.task', 'stock.picking',
    }

    def _portal_create(self, s: str) -> str:
        a      = self._attrs(s)
        model  = a.get('model', '')
        values = self._eval(a.get('values', '{}'))
        if not isinstance(values, dict):
            return "\n[Error: values must be a dict]"

        # ── res.partner: only allow creating child contacts of own partner ──────
        if model == 'res.partner' and self._portal_partner_id:
            parent_id = values.get('parent_id')
            if not parent_id:
                return (
                    "\n[Refused: portal users can only create child contacts. "
                    f"Set parent_id={self._portal_partner_id} to create a delivery address.]"
                )
            if parent_id != self._portal_partner_id:
                return (
                    f"\n[Refused: parent_id must be your own account "
                    f"(partner_id={self._portal_partner_id}). "
                    f"Requested parent_id={parent_id} was blocked.]"
                )
            # Default to delivery type if not specified
            values.setdefault('type', 'delivery')

        # ── Order-type models: lock partner_id to own account ───────────────────
        elif model in self._PARTNER_LOCKED_MODELS and self._portal_partner_id:
            requested = values.get('partner_id')
            if requested and requested != self._portal_partner_id:
                return (
                    f"\n[Refused: partner_id {requested} does not belong to your account. "
                    f"Your partner_id is {self._portal_partner_id}. "
                    f"If you need a different delivery address, first create it as a child "
                    f"contact with parent_id={self._portal_partner_id} and then set "
                    f"partner_shipping_id to that new address.]"
                )
            values['partner_id'] = self._portal_partner_id

        # Strip computed/readonly fields the LLM may include (Odoo rejects them on create)
        _COMPUTED = {'state', 'name', 'id', 'create_uid', 'write_uid',
                     'create_date', 'write_date', 'amount_total', 'amount_untaxed',
                     'amount_tax', 'invoice_status', 'delivery_status'}
        values = {k: v for k, v in values.items() if k not in _COMPUTED}

        try:
            new_id = create(self.session, model, values)
            return f"\n[Created: {model} id={new_id}]"
        except Exception as e:
            return f"\n[Odoo denied: {e}]"

    def _portal_delete(self, s: str) -> str:
        a     = self._attrs(s)
        model = a.get('model', '')
        ids   = self._eval(a.get('ids', '[]'))
        try:
            # Ownership check: all ids must belong to the portal user
            if self._portal_partner_id:
                owned = search_read(
                    self.session, model,
                    self._scope_domain(model, [['id', 'in', ids]]), ['id'], len(ids),
                )
                owned_ids = [r['id'] for r in owned]
                blocked = [i for i in ids if i not in owned_ids]
                if blocked:
                    return f"\n[Refused: ids {blocked} do not belong to your account.]"
            unlink(self.session, model, ids)
            return f"\n[Deleted: {model} ids={ids}]"
        except Exception as e:
            return f"\n[Odoo denied: {e}]"

    def _portal_export(self, s: str) -> str:
        """ODOO_EXPORT for portal users — flat table + optional pivot summary sheet."""
        import tempfile
        import os
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            from openpyxl.utils import get_column_letter
        except ImportError:
            return "\n[Export failed: openpyxl not installed. Run: pip install openpyxl]"

        a             = self._attrs(s)
        model         = a.get('model', 'sale.order')
        domain        = self._eval(a.get('domain', '[]'))
        fields        = self._eval(a.get('fields', '[]'))
        filename      = a.get('filename', 'export.xlsx')
        limit         = int(a.get('limit', 500))
        want_pivot    = a.get('pivot', 'false').lower() == 'true'
        pivot_index   = a.get('pivot_index', '')
        pivot_values  = a.get('pivot_values', '')
        pivot_aggfunc = a.get('pivot_aggfunc', 'sum')
        chart_type    = a.get('chart', '')        # bar, column, line, pie, area
        chart_title   = a.get('chart_title', '')

        try:
            records = search_read(
                self.session, model, self._scope_domain(model, domain), fields, limit,
            )
        except Exception as e:
            return f"\n[Export error fetching data: {e}]"

        if not records:
            return "\n[No records found to export.]"

        # Flatten Many2one (id, name) → name; False → ""
        def _clean(val):
            if isinstance(val, (list, tuple)) and len(val) == 2:
                return val[1]
            return "" if val is False else val

        headers = list(records[0].keys())
        rows    = [[_clean(rec.get(h)) for h in headers] for rec in records]

        # ── Styles ────────────────────────────────────────────────────
        header_font    = Font(bold=True, color="FFFFFF")
        header_fill    = PatternFill("solid", fgColor="2C5F8A")
        pivot_fill     = PatternFill("solid", fgColor="1F7A4B")
        total_fill     = PatternFill("solid", fgColor="D9E8F5")
        center         = Alignment(horizontal="center", vertical="center")
        thin           = Side(style="thin", color="BBBBBB")
        border         = Border(left=thin, right=thin, top=thin, bottom=thin)

        def _style_header(ws, row_num, ncols, fill):
            for col in range(1, ncols + 1):
                cell = ws.cell(row=row_num, column=col)
                cell.font      = header_font
                cell.fill      = fill
                cell.alignment = center
                cell.border    = border

        def _autowidth(ws):
            for col in ws.columns:
                max_len = max((len(str(c.value or "")) for c in col), default=8)
                ws.column_dimensions[get_column_letter(col[0].column)].width = min(max_len + 4, 40)

        wb = Workbook()

        # ── Sheet 1: Raw Data ─────────────────────────────────────────
        ws_data        = wb.active
        ws_data.title  = "Data"
        ws_data.append(headers)
        _style_header(ws_data, 1, len(headers), header_fill)
        ws_data.freeze_panes = "A2"
        ws_data.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"

        for r_idx, row in enumerate(rows, start=2):
            for c_idx, val in enumerate(row, start=1):
                cell        = ws_data.cell(row=r_idx, column=c_idx, value=val)
                cell.border = border
                if isinstance(val, (int, float)):
                    cell.number_format = '#,##0.00'

        _autowidth(ws_data)

        # ── Sheet 2: Pivot + Chart (optional) ────────────────────────
        pivot_info = ""
        if want_pivot and pivot_index and pivot_values:
            try:
                import pandas as pd
                from openpyxl.chart import BarChart, LineChart, PieChart, AreaChart, Reference

                df = pd.DataFrame(rows, columns=headers)
                df[pivot_values] = pd.to_numeric(df[pivot_values], errors='coerce').fillna(0)

                agg_map = {'sum': 'sum', 'count': 'count', 'mean': 'mean'}
                agg     = agg_map.get(pivot_aggfunc, 'sum')
                pivot   = df.groupby(pivot_index)[pivot_values].agg(agg).reset_index()
                pivot.columns = [pivot_index, f"{pivot_aggfunc}_{pivot_values}"]

                total_val = pivot.iloc[:, 1].sum()
                total_row = pd.DataFrame([["TOTAL", total_val]], columns=pivot.columns)
                pivot     = pd.concat([pivot, total_row], ignore_index=True)

                ws_piv      = wb.create_sheet("Pivot")
                piv_headers = list(pivot.columns)
                ws_piv.append(piv_headers)
                _style_header(ws_piv, 1, len(piv_headers), pivot_fill)
                ws_piv.freeze_panes = "A2"

                n_data = len(pivot)
                for r_idx, row in enumerate(pivot.itertuples(index=False), start=2):
                    is_total = r_idx == n_data + 1
                    for c_idx, val in enumerate(row, start=1):
                        cell        = ws_piv.cell(row=r_idx, column=c_idx, value=val)
                        cell.border = border
                        if is_total:
                            cell.fill = total_fill
                            cell.font = Font(bold=True)
                        if isinstance(val, float):
                            cell.number_format = '#,##0.00'
                _autowidth(ws_piv)

                # ── Chart ──────────────────────────────────────────────
                if chart_type and n_data > 1:
                    data_rows = n_data  # exclude total row from chart
                    labels = Reference(ws_piv, min_col=1, min_row=2, max_row=data_rows)
                    values_ref = Reference(ws_piv, min_col=2, min_row=1, max_row=data_rows)

                    if chart_type == 'pie':
                        chart = PieChart()
                        chart.add_data(values_ref, titles_from_data=True)
                        chart.set_categories(labels)
                    elif chart_type == 'line':
                        chart = LineChart()
                        chart.add_data(values_ref, titles_from_data=True)
                        chart.set_categories(labels)
                        chart.style = 10
                    elif chart_type == 'area':
                        chart = AreaChart()
                        chart.add_data(values_ref, titles_from_data=True)
                        chart.set_categories(labels)
                    else:  # bar / column (default)
                        chart = BarChart()
                        chart.barDir = "col" if chart_type == "column" else "bar"
                        chart.add_data(values_ref, titles_from_data=True)
                        chart.set_categories(labels)
                        chart.style = 10

                    chart.title  = chart_title or f"{pivot_aggfunc} of {pivot_values} by {pivot_index}"
                    chart.width  = 20
                    chart.height = 14
                    ws_piv.add_chart(chart, "D2")

                pivot_info = f" + pivot by '{pivot_index}'" + (f" + {chart_type} chart" if chart_type else "")

            except ImportError:
                pivot_info = " (pivot skipped: pandas not installed)"
            except Exception as e:
                pivot_info = f" (pivot error: {e})"

        export_dir = os.path.join(tempfile.gettempdir(), "psrag_exports")
        os.makedirs(export_dir, exist_ok=True)
        filepath = os.path.join(export_dir, filename)
        wb.save(filepath)

        return (
            f"\n[Export ready: {len(records)} row(s){pivot_info}]\n"
            f"Download: /psrag/download/{filename}"
        )

    def _search(self, s: str) -> str:
        a = self._attrs(s)
        model = a.get('model', '')
        domain = self._eval(a.get('domain', '[]'))
        fields = self._eval(a.get('fields', '[]'))
        limit = int(a.get('limit', 80))
        try:
            records = search_read(self.session, model, domain, fields, limit)
            return self._fmt(records, model)
        except Exception as e:
            return f"\n[Odoo error: {e}]"

    def _read(self, s: str) -> str:
        a = self._attrs(s)
        model = a.get('model', '')
        record_id = int(a.get('id', 0))
        fields = self._eval(a.get('fields', '[]'))
        try:
            records = read(self.session, model, [record_id], fields)
            return self._fmt(records, model)
        except Exception as e:
            return f"\n[Odoo error: {e}]"

    def _write(self, s: str) -> str:
        a = self._attrs(s)
        model = a.get('model', '')
        record_id = int(a.get('id', 0))
        values = self._eval(a.get('values', '{}'))
        safe_values, stripped = self.guard.filter_write_values(model, values)
        if not safe_values:
            return f"\n[DENIED by policy: all write fields are restricted on {model}]"
        try:
            write(self.session, model, [record_id], safe_values)
            note = f"  (fields {stripped} stripped by policy)" if stripped else ""
            return f"\n[Written: {model} id={record_id}{note}]"
        except Exception as e:
            return f"\n[Odoo error: {e}]"

    def _create(self, s: str) -> str:
        a = self._attrs(s)
        model = a.get('model', '')
        values = self._eval(a.get('values', '{}'))
        safe_values, stripped = self.guard.filter_write_values(model, values)
        try:
            new_id = create(self.session, model, safe_values)
            note = f"  (fields {stripped} stripped by policy)" if stripped else ""
            return f"\n[Created: {model} id={new_id}{note}]"
        except Exception as e:
            return f"\n[Odoo error: {e}]"

    def _delete(self, s: str) -> str:
        a = self._attrs(s)
        model = a.get('model', '')
        ids = self._eval(a.get('ids', '[]'))
        try:
            unlink(self.session, model, ids)
            return f"\n[Deleted: {model} ids={ids}]"
        except Exception as e:
            return f"\n[Odoo error: {e}]"

    def _fields(self, s: str) -> str:
        a = self._attrs(s)
        model = a.get('model', '')
        try:
            all_fields = get_fields(self.session, model)
            allowed = self.guard._allowed(model)  # None = unrestricted
            lines = [f"\n[Fields: {model}]"]
            for name, info in sorted(all_fields.items()):
                if allowed is None or name in allowed or name == 'id':
                    req = " *" if info.get('required') else ""
                    lines.append(f"  {name}: {info.get('type')}{req} — {info.get('string')}")
            return "\n".join(lines)
        except Exception as e:
            return f"\n[Odoo error: {e}]"

    # ------------------------------------------------------------------
    # Codebase file tools
    # ------------------------------------------------------------------

    _ALLOWED_EXTENSIONS = {'.py', '.xml', '.js', '.csv', '.yaml', '.yml', '.rst', '.md'}
    _MAX_GREP_RESULTS   = 60
    _MAX_FILE_LINES     = 300

    def _safe_path(self, rel: str) -> Path:
        """Resolve a relative path under ODOO_BASE; raise if it escapes."""
        from ai_psrag.config import ODOO_BASE
        resolved = (ODOO_BASE / rel).resolve()
        if not str(resolved).startswith(str(ODOO_BASE.resolve())):
            raise ValueError("Path outside project root")
        return resolved

    def _file_grep(self, s: str) -> str:
        """FILE_GREP — search for a text/regex pattern in source files."""
        from ai_psrag.config import ODOO_BASE
        a       = self._attrs(s)
        pattern = a.get('pattern', '').strip()
        rel     = a.get('path', '').strip()

        if not pattern:
            return "\n[FILE_GREP error: pattern is required]"

        try:
            root = self._safe_path(rel)
        except ValueError as e:
            return f"\n[FILE_GREP error: {e}]"

        try:
            rx = re.compile(pattern, re.IGNORECASE)
        except re.error as e:
            return f"\n[FILE_GREP error: invalid pattern — {e}]"

        matches = []
        for f in sorted(root.rglob('*')):
            if not f.is_file():
                continue
            if f.suffix not in self._ALLOWED_EXTENSIONS:
                continue
            # skip noisy dirs
            if any(p in {'__pycache__', '.git', 'node_modules', 'i18n'} for p in f.parts):
                continue
            try:
                for lineno, line in enumerate(f.read_text(errors='replace').splitlines(), 1):
                    if rx.search(line):
                        rel_path = f.relative_to(ODOO_BASE)
                        matches.append(f"  {rel_path}:{lineno}: {line.strip()}")
                        if len(matches) >= self._MAX_GREP_RESULTS:
                            break
            except Exception:
                continue
            if len(matches) >= self._MAX_GREP_RESULTS:
                break

        if not matches:
            return f"\n[FILE_GREP: no matches for '{pattern}']"
        header = f"\n[FILE_GREP '{pattern}' — {len(matches)} match(es)"
        if len(matches) == self._MAX_GREP_RESULTS:
            header += " (truncated)"
        header += "]"
        return header + "\n" + "\n".join(matches)

    def _file_find(self, s: str) -> str:
        """FILE_FIND — find files by glob name pattern."""
        from ai_psrag.config import ODOO_BASE
        a    = self._attrs(s)
        name = a.get('name', '').strip()
        rel  = a.get('path', '').strip()

        if not name:
            return "\n[FILE_FIND error: name is required]"

        try:
            root = self._safe_path(rel)
        except ValueError as e:
            return f"\n[FILE_FIND error: {e}]"

        found = []
        for f in sorted(root.rglob(name)):
            if any(p in {'__pycache__', '.git', 'node_modules'} for p in f.parts):
                continue
            found.append(f"  {f.relative_to(ODOO_BASE)}")
            if len(found) >= 50:
                break

        if not found:
            return f"\n[FILE_FIND: no files matching '{name}']"
        header = f"\n[FILE_FIND '{name}' — {len(found)} file(s)"
        if len(found) == 50:
            header += " (truncated)"
        header += "]"
        return header + "\n" + "\n".join(found)

    def _file_read(self, s: str) -> str:
        """FILE_READ — read a file relative to the project root."""
        from ai_psrag.config import ODOO_BASE
        a   = self._attrs(s)
        rel = a.get('path', '').strip()

        if not rel:
            return "\n[FILE_READ error: path is required]"

        try:
            fpath = self._safe_path(rel)
        except ValueError as e:
            return f"\n[FILE_READ error: {e}]"

        if not fpath.is_file():
            return f"\n[FILE_READ error: file not found — {rel}]"

        if fpath.suffix not in self._ALLOWED_EXTENSIONS:
            return f"\n[FILE_READ error: file type '{fpath.suffix}' not readable]"

        try:
            lines = fpath.read_text(errors='replace').splitlines()
        except Exception as e:
            return f"\n[FILE_READ error: {e}]"

        truncated = len(lines) > self._MAX_FILE_LINES
        visible   = lines[:self._MAX_FILE_LINES]
        header    = f"\n[FILE_READ {fpath.relative_to(ODOO_BASE)} — {len(lines)} lines"
        if truncated:
            header += f", showing first {self._MAX_FILE_LINES}"
        header += "]\n"
        return header + "\n".join(f"{i+1:4}: {l}" for i, l in enumerate(visible))

    def _sql(self, s: str) -> str:
        a = self._attrs(s)
        query = a.get('query', '').strip()
        limit = int(a.get('limit', 100))

        if not query:
            return "\n[SQL error: no query provided]"

        try:
            rows = execute_sql(self.session.db, query, limit)
            if not rows:
                return "\n[SQL: no rows returned]"
            lines = [f"\n[SQL result: {len(rows)} row(s)]"]
            for row in rows:
                lines.append("  " + "  |  ".join(f"{k}: {v}" for k, v in row.items()))
            return "\n".join(lines)
        except Exception as e:
            err = str(e)
            if 'Connection refused' in err or 'could not connect' in err.lower():
                return "\n[SQL not available: direct database access is not supported on cloud-hosted Odoo (odoo.sh). Use ODOO_SEARCH instead.]"
            return f"\n[SQL error: {err}]"