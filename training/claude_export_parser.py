"""
Claude Export Parser Conversations -> Training Data (PSRAG Version)
=====================================================================
Processes the Claude.ai data export and filters all Odoo 19.0 relevant 
conversations to be saved as JSONL.

Output:
    ai_psrag/training/data/claude_sessions.jsonl
"""

import json
import argparse
import re
from pathlib import Path

OUTPUT = Path("/Users/admin/PycharmProjects/19.0/ai_psrag/training/data")
OUTPUT.mkdir(parents=True, exist_ok=True)

# Keywords that mark a conversation as Odoo 19.0 relevant
ODOO_KEYWORDS = {
    # Core & Versions
    "odoo", "19.0", "18.0", "17.0", "16.0", "orm", "api", "sudo", "env",

    # Model Base Classes
    "transientmodel", "abstractmodel", "models.model",
    "_name", "_inherit", "_description", "_rec_name", "_sql_constraints",

    # Standard Models (Tech Names)
    "account.move", "account.account", "account.payment", "account.tax",
    "account.journal", "res.partner", "res.company", "res.users",
    "sale.order", "purchase.order", "product.template", "product.product",
    "stock.picking", "stock.move", "hr.employee", "hr.leave", "hr.payslip",
    "project.task", "project.project", "crm.lead",
    "ir.ui.view", "ir.model", "ir.actions", "ir.rule", "ir.sequence",
    "ir.config_parameter", "res.config.settings",
    "mail.thread", "mail.activity",

    # Technical Concepts & ORM Methods
    "compute", "onchange", "constrains", "depends", "browse", "search",
    "write", "create", "unlink", "mapped", "filtered", "sorted",
    "read_group", "name_get", "name_search", "default_get",
    "with_context", "with_company", "company_ids", "company_id",

    # Field Types
    "fields.many2one", "fields.one2many", "fields.many2many",
    "fields.char", "fields.integer", "fields.float", "fields.boolean",
    "fields.selection", "fields.date", "fields.datetime", "fields.binary",
    "fields.html", "fields.monetary",

    # Frontend & UI
    "qweb", "owl", "javascript", "xpath", "kanban", "tree", "form",
    "action_window", "menuitem", "widget", "component",
    "t-if", "t-foreach", "t-esc", "t-field",
    "statusbar", "many2many_tags", "notebook",

    # Accounting & PSRAG specific
    "skr04", "skr03", "datev", "psrag", "psrag", "accounting", "invoice",
    "rechnung", "tax", "reconcile", "payment", "journal",
    "debit", "credit", "fiscal_position", "analytic",

    # Development & Integration
    "manifest", "module", "init", "update", "odoo-bin", "scaffold",
    "xmlrpc", "jsonrpc", "portal", "controller", "mixin", "inherit",
    "http.route", "mail_thread", "mail.activity.mixin",
}


def is_odoo_relevant(text: str) -> bool:
    """Checks if the text contains at least 2 Odoo-related keywords."""
    text_l = text.lower()
    return sum(1 for kw in ODOO_KEYWORDS if kw in text_l) >= 2


def to_mlx_format(human: str, assistant: str) -> dict:
    """Formats the conversation into MLX-LM compatible chat format."""
    return {
        "text": (
            f"<|im_start|>user\n{human.strip()}<|im_end|>\n"
            f"<|im_start|>assistant\n{assistant.strip()}<|im_end|>"
        )
    }


def parse_claude_export(export_path: Path) -> list:
    """
    Parses the official Claude.ai JSON export.
    Filters relevant Odoo pairs and returns them in MLX format.
    """
    try:
        data = json.loads(export_path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"Error reading JSON: {e}")
        return []

    conversations = data if isinstance(data, list) else data.get("conversations", [])

    pairs    = []
    skipped  = 0
    included = 0

    for conv in conversations:
        messages = conv.get("chat_messages", [])
        if not messages:
            continue

        i = 0
        while i < len(messages) - 1:
            msg      = messages[i]
            next_msg = messages[i + 1]

            sender      = msg.get("sender", "")
            next_sender = next_msg.get("sender", "")

            def get_text(m):
                if "text" in m:
                    return str(m["text"])
                content = m.get("content", [])
                if isinstance(content, list):
                    return " ".join(
                        c.get("text", "") for c in content
                        if isinstance(c, dict) and c.get("type") == "text"
                    )
                return str(content)

            if sender == "human" and next_sender == "assistant":
                human_text     = get_text(msg)
                assistant_text = get_text(next_msg)

                combined = human_text + " " + assistant_text
                # Filter by relevance and minimum response length
                if is_odoo_relevant(combined) and len(assistant_text) > 100:
                    pairs.append(to_mlx_format(human_text, assistant_text))
                    included += 1
                else:
                    skipped += 1
                i += 2
            else:
                i += 1
    
    print(f"  Total conversations found: {len(conversations)}")
    print(f"  Relevant pairs included:   {included}")
    print(f"  Pairs skipped:             {skipped}")
    return pairs


def main():
    parser = argparse.ArgumentParser(description="Claude Export → PSRAG Training Data")
    parser.add_argument("--export", help="Path to your conversations.json file")
    args = parser.parse_args()

    if not args.export:
        print("Error: Please provide the path to your export using --export.")
        return

    export_path = Path(args.export)
    if not export_path.exists():
        print(f"Error: File not found at {export_path}")
        return

    print(f"Processing Claude Export: {export_path}")
    pairs = parse_claude_export(export_path)
    
    if not pairs:
        print("No relevant Odoo conversations found.")
        return

    out_path = OUTPUT / "claude_sessions.jsonl"
    with open(out_path, "w", encoding="utf-8") as f:
        for p in pairs:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    print(f"\n✓ Saved: {out_path} ({len(pairs)} pairs)")


if __name__ == "__main__":
    main()
