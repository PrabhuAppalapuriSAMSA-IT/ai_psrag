"""
EscalationService — Live chat handoff to human support team
============================================================
When a portal user needs human support, this service:
  1. Creates a Helpdesk ticket (auto-assigned by Odoo's team assignment rules)
  2. Creates a private discuss.channel with the full AI conversation history
  3. Cross-links ticket ↔ channel so the agent can switch between them
  4. Adds the assigned agent + portal user as channel members
  5. Returns ticket and channel details so the widget can show the user a confirmation

If no Support Team is configured, falls back to adding all members of the
configured Support Group directly to the channel (no ticket created).

Trigger conditions (checked by the agent):
  - User explicitly requests human support
  - Keyword match via should_escalate()
"""

import os
import re
import requests as _http
from ai_psrag.odoo_gateway import OdooSession
from ai_psrag.config import ODOO_URL as _ODOO_BASE, OLLAMA_BASE_URL as _OLLAMA, MODEL_CODE as _MODEL


# Fallback group XML ID when no Support Team is configured in Odoo Settings.
SUPPORT_GROUP_XML_ID = os.getenv("SUPPORT_GROUP_XML_ID", "helpdesk.group_helpdesk_manager")


class EscalationService:
    def __init__(self, session: OdooSession):
        self.session = session
        self.odoo = session.odoo

    def escalate(self, conversation: list, topic: str = "") -> dict:
        """
        Create a Helpdesk ticket + Discuss channel and hand off the conversation.

        Returns:
            {
                "channel_id": int, "channel_name": str, "channel_url": str,
                "ticket_id": int|None, "ticket_name": str|None, "ticket_url": str|None,
                "assigned_agent": str|None,
                "agents": list,
            }
        """
        channel_name = self._channel_name(topic)
        channel_id = self._create_channel(channel_name)
        self._post_history(channel_id, conversation, topic)

        ticket_info = self._create_helpdesk_ticket(channel_id, conversation, topic)

        if ticket_info and ticket_info.get("assigned_partner_id"):
            # Add only the assigned agent to keep the channel focused
            self.odoo.env["discuss.channel"].browse(channel_id).add_members(
                partner_ids=[ticket_info["assigned_partner_id"]]
            )
            agents = [{"name": ticket_info["assigned_agent"], "email": ""}]
        else:
            # No team / no auto-assignment → fall back to group members
            agents = self._add_support_agents(channel_id)

        self._add_portal_user(channel_id)

        channel_url = "%s/web#action=mail.action_discuss&active_id=mail.channel_%d" % (_ODOO_BASE.rstrip('/'), channel_id)
        return {
            "channel_id": channel_id,
            "channel_name": channel_name,
            "channel_url": channel_url,
            # keep "url" as alias for backwards compat with api_server.py
            "url": channel_url,
            "agents": agents,
            "ticket_id": ticket_info.get("ticket_id") if ticket_info else None,
            "ticket_name": ticket_info.get("ticket_name") if ticket_info else None,
            "ticket_url": ticket_info.get("ticket_url") if ticket_info else None,
            "assigned_agent": ticket_info.get("assigned_agent") if ticket_info else None,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _channel_name(self, topic):
        from datetime import datetime
        ts = datetime.now().strftime("%Y-%m-%d %H:%M")
        base = "Support: %s — %s" % (self.session.login, ts)
        if topic:
            base = "Support: %s (%s)" % (topic[:50].strip(), self.session.login)
        return base

    def _create_channel(self, name):
        channel_id = self.odoo.env["discuss.channel"].create({
            "name": name,
            "channel_type": "channel",
            "description": "Escalated from AI assistant by %s" % self.session.login,
        })
        return channel_id

    def _post_history(self, channel_id, conversation, topic):
        """Post the AI conversation as the first message in the channel."""
        if not conversation:
            return

        lines = ["**AI Assistant Conversation — escalated by %s**" % self.session.login, ""]
        if topic:
            lines += ["**Topic:** %s" % topic, ""]

        for msg in conversation:
            role = msg.get("role", "")
            content = msg.get("content", "").strip()
            if role == "user":
                lines.append("**User:** %s" % content)
            elif role == "assistant":
                lines.append("**Assistant:** %s" % content)
            lines.append("")

        self.odoo.env["discuss.channel"].browse(channel_id).message_post(
            body="\n".join(lines),
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )

    def _summarize_conversation(self, conversation):
        """
        Ask the LLM to produce a 2-3 sentence summary of the user's issue.
        Uses up to the last 30 messages. Returns None on any failure.
        """
        if not conversation or len(conversation) < 2:
            return None
        try:
            recent = conversation[-30:]
            lines = []
            for msg in recent:
                role = msg.get("role", "")
                content = msg.get("content", "").strip()
                if role == "user":
                    lines.append("User: " + content)
                elif role == "assistant":
                    # Truncate long assistant messages to keep prompt compact
                    lines.append("Assistant: " + content[:400])

            transcript = "\n".join(lines)
            resp = _http.post(
                "%s/api/chat" % _OLLAMA.rstrip("/"),
                json={
                    "model": _MODEL,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are a support ticket summarizer. "
                                "Read the conversation and write exactly 2-3 sentences covering: "
                                "(1) what the user's problem is, "
                                "(2) what was already tried or discussed, "
                                "(3) what the user needs from the support team. "
                                "Be factual. Do not invent details not present in the conversation. "
                                "Reply in the same language as the conversation."
                            ),
                        },
                        {
                            "role": "user",
                            "content": "Summarize this support conversation:\n\n" + transcript,
                        },
                    ],
                    "stream": False,
                    "options": {"temperature": 0.1, "num_predict": 250},
                },
                timeout=45,
            )
            resp.raise_for_status()
            summary = resp.json().get("message", {}).get("content", "").strip()
            # Strip Qwen3 think tokens if present
            summary = re.sub(r"<think>[\s\S]*?</think>", "", summary, flags=re.IGNORECASE).strip()
            return summary or None
        except Exception:
            return None

    def _resolve_support_team_id(self):
        """Return the helpdesk.team ID from Odoo config parameter, or None."""
        try:
            params = self.odoo.env["ir.config_parameter"].search_read(
                [["key", "=", "psrag_assistant.support_team_id"]],
                ["value"],
            )
            if params and params[0].get("value"):
                return int(params[0]["value"])
        except Exception:
            pass
        return None

    def _resolve_support_group_id(self):
        """Return the res.groups ID from config parameter, or fall back to env var."""
        try:
            params = self.odoo.env["ir.config_parameter"].search_read(
                [["key", "=", "psrag_assistant.support_group_id"]],
                ["value"],
            )
            if params and params[0].get("value"):
                return int(params[0]["value"])
        except Exception:
            pass

        # Fall back to XML ID from env var
        try:
            parts = SUPPORT_GROUP_XML_ID.split(".", 1)
            group_imd = self.odoo.env["ir.model.data"].search_read(
                [["module", "=", parts[0]],
                 ["name", "=", parts[1]],
                 ["model", "=", "res.groups"]],
                ["res_id"],
            )
            if group_imd:
                return group_imd[0]["res_id"]
        except Exception:
            pass
        return None

    def _create_helpdesk_ticket(self, channel_id, conversation, topic):
        """
        Create a helpdesk.ticket for this escalation.

        Returns a dict with ticket_id, ticket_name, ticket_url, assigned_partner_id,
        assigned_agent — or None if ticket creation fails or no team is configured.
        """
        try:
            team_id = self._resolve_support_team_id()
            if team_id is None:
                return None

            # Portal user info
            user_data = self.odoo.env["res.users"].read(
                [self.session.uid], ["partner_id", "name"]
            )
            partner_id = user_data[0]["partner_id"][0] if user_data else None
            user_name = user_data[0]["name"] if user_data else self.session.login

            channel_url = "%s/web#action=mail.action_discuss&active_id=mail.channel_%d" % (
                _ODOO_BASE.rstrip('/'), channel_id
            )

            # AI-generated issue summary (up to last 30 messages)
            summary = self._summarize_conversation(conversation)

            # Build HTML ticket description
            desc_lines = [
                "<p><strong>Escalated from AI Assistant</strong> by %s</p>" % user_name,
                "<p>Live chat: <a href='%s'>Open Discuss Channel</a></p>" % channel_url,
            ]
            if summary:
                desc_lines += [
                    "<hr/>",
                    "<p><strong>Issue Summary (AI-generated):</strong></p>",
                    "<p>%s</p>" % summary.replace("\n", "<br/>"),
                ]
            desc_lines += [
                "<hr/>",
                "<p><strong>Full conversation (last 30 messages):</strong></p>",
            ]
            for msg in conversation[-30:]:
                role = msg.get("role", "")
                content = msg.get("content", "").strip().replace("\n", "<br/>")
                if role == "user":
                    desc_lines.append("<p><strong>User:</strong> %s</p>" % content)
                elif role == "assistant":
                    desc_lines.append("<p><strong>Assistant:</strong> %s</p>" % content)

            ticket_name = (topic[:100] if topic else "Support request from %s" % user_name)
            vals = {
                "name": ticket_name,
                "description": "\n".join(desc_lines),
                "team_id": team_id,
            }
            if partner_id:
                vals["partner_id"] = partner_id

            ticket_id = self.odoo.env["helpdesk.ticket"].create(vals)

            # Read back to get auto-assigned agent (may be empty for manual assignment)
            ticket_data = self.odoo.env["helpdesk.ticket"].read(
                [ticket_id], ["name", "user_id"]
            )
            ticket = ticket_data[0] if ticket_data else {}
            ticket_url = "%s/web#model=helpdesk.ticket&id=%d&view_type=form" % (_ODOO_BASE.rstrip('/'), ticket_id)

            assigned_partner_id = None
            assigned_agent = None
            user_id_field = ticket.get("user_id")
            if user_id_field:
                assigned_uid = user_id_field[0]
                agent_data = self.odoo.env["res.users"].read(
                    [assigned_uid], ["partner_id", "name"]
                )
                if agent_data and agent_data[0].get("partner_id"):
                    assigned_partner_id = agent_data[0]["partner_id"][0]
                    assigned_agent = agent_data[0]["name"]

            # Post ticket link back into the Discuss channel
            ticket_msg = "<p>Helpdesk ticket: <a href='%s'>#%d — %s</a></p>" % (
                ticket_url, ticket_id, ticket.get("name", ticket_name)
            )
            if assigned_agent:
                ticket_msg += "<p>Assigned to: <strong>%s</strong></p>" % assigned_agent
            self.odoo.env["discuss.channel"].browse(channel_id).message_post(
                body=ticket_msg,
                message_type="comment",
                subtype_xmlid="mail.mt_comment",
            )

            return {
                "ticket_id": ticket_id,
                "ticket_name": ticket.get("name", ticket_name),
                "ticket_url": ticket_url,
                "assigned_partner_id": assigned_partner_id,
                "assigned_agent": assigned_agent,
                "summary": summary,
            }

        except Exception:
            return None

    def _add_support_agents(self, channel_id):
        """Fallback: add all members of the support group to the channel."""
        try:
            group_id = self._resolve_support_group_id()
            if group_id is None:
                return []

            group_data = self.odoo.env["res.groups"].read([group_id], ["user_ids"])
            user_ids = group_data[0].get("user_ids", []) if group_data else []
            if not user_ids:
                return []

            users_data = self.odoo.env["res.users"].read(
                user_ids, ["partner_id", "name", "email"]
            )
            partner_ids = [u["partner_id"][0] for u in users_data if u.get("partner_id")]
            if partner_ids:
                self.odoo.env["discuss.channel"].browse(channel_id).add_members(
                    partner_ids=partner_ids
                )
            return [{"name": u["name"], "email": u["email"]} for u in users_data]

        except Exception:
            return []

    def _add_portal_user(self, channel_id):
        """Ensure the escalating user is a member of the channel."""
        try:
            user_data = self.odoo.env["res.users"].read([self.session.uid], ["partner_id"])
            partner_id = user_data[0]["partner_id"][0] if user_data else None
            if partner_id:
                self.odoo.env["discuss.channel"].browse(channel_id).add_members(
                    partner_ids=[partner_id]
                )
        except Exception:
            pass


# ------------------------------------------------------------------
# Escalation trigger detection
# ------------------------------------------------------------------

# Exact phrases that always trigger escalation — grouped by language
_ESCALATION_EXACT = {
    # ── English ──────────────────────────────────────────────────
    "connect me to support", "connect me to a human", "connect me to an agent",
    "connect me with support", "connect me with a human", "connect me with an agent",
    "connect me with the support", "connect me with the human",
    "talk to a human", "talk to a real person", "talk to someone real",
    "speak to a human", "speak to a person", "speak to a real person",
    "i need a human", "i want a human", "i need a real person",
    "escalate this", "escalate to support", "escalate to human",
    "live chat with support", "live agent",
    # ── German ───────────────────────────────────────────────────
    "mit einem menschen sprechen", "mit support verbinden",
    "menschlichen support", "echten mitarbeiter", "mit einem agenten verbinden",
    "ich brauche einen menschen", "ich möchte mit jemandem sprechen",
    "verbinde mich mit dem support", "verbinde mich mit einem mitarbeiter",
    "mit dem vertrieb verbinden", "mit dem verkauf verbinden",
    "kannst du mich verbinden", "bitte verbinde mich",
    # ── French ───────────────────────────────────────────────────
    "parler à un humain", "parler avec un agent", "parler à quelqu'un",
    "connecte-moi au support", "mettre en contact avec un agent",
    "je veux parler à un conseiller", "je veux parler à quelqu'un",
    "transférer à un agent", "service client humain",
    "un conseiller humain", "parler à un vrai conseiller",
    # ── Spanish ──────────────────────────────────────────────────
    "hablar con un agente", "hablar con alguien", "hablar con una persona",
    "conectar con soporte", "conectarme con el equipo",
    "necesito hablar con alguien", "quiero hablar con una persona real",
    "transferir a un agente", "atención humana",
    # ── Italian ──────────────────────────────────────────────────
    "parlare con un agente", "parlare con qualcuno", "parlare con una persona",
    "mettermi in contatto con il supporto", "voglio parlare con qualcuno",
    "trasferire a un operatore", "supporto umano",
    # ── Dutch ────────────────────────────────────────────────────
    "verbinden met een medewerker", "spreken met iemand",
    "doorverbinden naar support", "ik wil met iemand spreken",
    "verbind me met de klantenservice",
    # ── Turkish ──────────────────────────────────────────────────
    "bir insan ile konuşmak istiyorum", "destek ekibiyle bağlan",
    "müşteri temsilcisine bağlan", "canlı destek",
    "gerçek bir kişiyle konuşmak istiyorum",
    # ── Portuguese ───────────────────────────────────────────────
    "falar com um agente", "falar com alguém", "falar com uma pessoa",
    "conectar com o suporte", "quero falar com alguém",
    "transferir para um atendente", "atendimento humano",
    # ── Polish ───────────────────────────────────────────────────
    "porozmawiać z agentem", "porozmawiać z kimś", "połącz mnie z supportem",
    "chcę rozmawiać z człowiekiem", "przekieruj do agenta",
    # ── Romanian ─────────────────────────────────────────────────
    "vorbi cu un agent", "conectați-mă cu suportul", "vreau să vorbesc cu cineva",
    "transfer la un operator",
    # ── Czech ────────────────────────────────────────────────────
    "mluvit s agentem", "spojit se s podporou", "chci mluvit s někým",
    "přepojit na agenta",
    # ── Hungarian ────────────────────────────────────────────────
    "szeretnék egy ügyintézővel beszélni", "kapcsolj össze az ügyfélszolgálattal",
    "emberi segítség", "átkapcsolás ügynökhöz",
    # ── Swedish ──────────────────────────────────────────────────
    "prata med en agent", "koppla mig till support", "vill prata med någon",
    "överför till en handläggare",
    # ── Norwegian ────────────────────────────────────────────────
    "snakke med en agent", "koble meg til support", "vil snakke med noen",
    # ── Danish ───────────────────────────────────────────────────
    "tale med en agent", "forbind mig med support", "vil tale med nogen",
    # ── Finnish ──────────────────────────────────────────────────
    "puhua agentin kanssa", "yhdistä minut tukeen", "haluan puhua jonkun kanssa",
    # ── Greek ────────────────────────────────────────────────────
    "μιλήσω με έναν πράκτορα", "συνδέστε με με την υποστήριξη",
    "θέλω να μιλήσω με κάποιον",
}

# Two-signal detection (English): contact verb + human noun in the same message
_CONTACT_WORDS = {
    "connect", "talk", "speak", "chat", "reach", "transfer", "escalate",
    "contact", "call", "forward", "patch", "put me through", "put me in touch",
    "get me", "need to speak", "need to talk", "want to speak", "want to talk",
}
_HUMAN_WORDS = {
    "human", "agent", "person", "representative", "staff",
    "real person", "live person", "someone", "somebody",
    "team", "department", "manager", "supervisor", "colleague",
    "sales", "sales team", "support team", "account manager",
    "advisor", "consultant", "specialist",
}

# Two-signal pairs for non-English languages: (contact_words, human_words)
_MULTILANG_SIGNALS = [
    # German
    ({"verbinden", "sprechen", "weiterleiten", "übertragen", "kontaktieren"},
     {"mitarbeiter", "mensch", "person", "berater", "agent", "support", "vertrieb",
      "verkauf", "team", "abteilung", "ansprechpartner"}),
    # French
    ({"parler", "connecter", "transférer", "contacter", "joindre", "mettre en contact"},
     {"agent", "conseiller", "humain", "personne", "quelqu'un", "équipe",
      "service", "représentant"}),
    # Spanish
    ({"hablar", "conectar", "transferir", "contactar", "comunicar"},
     {"agente", "persona", "alguien", "equipo", "asesor", "representante",
      "soporte", "ventas"}),
    # Italian
    ({"parlare", "collegare", "trasferire", "contattare"},
     {"agente", "persona", "qualcuno", "operatore", "consulente", "team"}),
    # Dutch
    ({"spreken", "verbinden", "doorverbinden", "contacteren"},
     {"medewerker", "iemand", "persoon", "agent", "team", "adviseur"}),
    # Turkish
    ({"konuşmak", "bağlanmak", "aktarmak", "ulaşmak"},
     {"temsilci", "insan", "biri", "ekip", "danışman", "destek"}),
    # Portuguese
    ({"falar", "conectar", "transferir", "contatar", "ligar"},
     {"agente", "pessoa", "alguém", "atendente", "equipe", "consultor"}),
    # Polish
    ({"porozmawiać", "połączyć", "przekierować", "skontaktować"},
     {"agentem", "kimś", "człowiekiem", "pracownikiem", "zespołem"}),
    # Romanian
    ({"vorbi", "conecta", "transfera", "contacta"},
     {"agent", "cineva", "persoană", "operator", "echipă"}),
    # Czech
    ({"mluvit", "spojit", "přepojit", "kontaktovat"},
     {"agentem", "někým", "člověkem", "pracovníkem", "týmem"}),
    # Hungarian
    ({"beszélni", "kapcsolni", "átkapcsolni", "felvenni"},
     {"ügyintézővel", "valakivel", "emberrel", "csapattal", "tanácsadóval"}),
    # Swedish
    ({"prata", "koppla", "överföra", "kontakta"},
     {"agent", "någon", "person", "handläggare", "team"}),
    # Norwegian
    ({"snakke", "koble", "overføre", "kontakte"},
     {"agent", "noen", "person", "saksbehandler", "team"}),
    # Danish
    ({"tale", "forbinde", "overføre", "kontakte"},
     {"agent", "nogen", "person", "sagsbehandler", "team"}),
    # Finnish
    ({"puhua", "yhdistää", "siirtää", "ottaa yhteyttä"},
     {"agentin", "jonkun", "henkilön", "tiimin", "neuvonantajan"}),
]


def should_escalate(user_message):
    """Return True if the message is explicitly requesting human support."""
    lower = user_message.lower()

    # 1. Exact phrases (all languages)
    if any(phrase in lower for phrase in _ESCALATION_EXACT):
        return True

    # 2. English two-signal: contact verb + human noun
    if any(w in lower for w in _CONTACT_WORDS) and any(w in lower for w in _HUMAN_WORDS):
        return True

    # 3. Non-English two-signal pairs
    for contact_set, human_set in _MULTILANG_SIGNALS:
        if any(w in lower for w in contact_set) and any(w in lower for w in human_set):
            return True

    return False