"""
Synthetic Training Data Generator via Claude API (PSRAG Version)
==============================================================
Generates two types of training pairs:
  1. Knowledge Q&A  — Odoo technical/functional questions answered from knowledge
  2. Tool-use       — Questions that require live DB access, answered using ODOO_* tags

The tool-use examples teach the model WHEN and HOW to emit tool tags so the
OdooAgent can execute them against the live database.

Output:
    ai_psrag/training/data/synthetic.jsonl      (knowledge)
    ai_psrag/training/data/tool_use.jsonl       (tool-use)
"""

import json
import os
import sys
import time
from pathlib import Path
from dotenv import load_dotenv

BASE = Path("/Users/admin/PycharmProjects/19.0")
load_dotenv(BASE / "ai_psrag" / ".env")

try:
    import anthropic
except ImportError:
    anthropic = None

OUTPUT = Path("/Users/admin/PycharmProjects/19.0/ai_psrag/training/data")
OUTPUT.mkdir(parents=True, exist_ok=True)

# Import comprehensive topic lists from odoo_topics.py
# To add domains or scenarios, edit odoo_topics.py — not this file.
sys.path.insert(0, str(Path(__file__).parent))
from odoo_topics import TOPICS as _EXTRA_TOPICS, TOOL_SCENARIOS as _EXTRA_TOOL_SCENARIOS

# ── Knowledge Q&A topics ──────────────────────────────────────────────────────
# Legacy topics below are merged with odoo_topics.py at the bottom of each list.

TOPICS = [
    # Odoo ORM & Models (Advanced)
    "Odoo 19.0 ORM: Differences between store=True and compute without store",
    "Odoo 19.0: account.account company_ids vs company_id migration patterns",
    "Odoo 19.0: Implementing portal.mixin access_token workflows",
    "Odoo 19.0: Overriding account.move action_post with custom validation and UserErrors",
    "Odoo 19.0: Using Many2many fields in complex domain filters",
    "Odoo 19.0: _compute methods with @api.depends on nested related fields",
    "Odoo 19.0: Implementing custom sequence numbers (ir.sequence) in new models",

    # German Accounting & Localization
    "SKR04: Chart of accounts and account_type mapping in Odoo 19.0",
    "SKR04: Migrating 4-digit to 6-digit account codes via Odoo Shell",
    "Configuring DATEV Export and mapping for Odoo 19.0",
    "German VAT: Setting up account.tax and tax groups in Odoo 19.0",

    # Frontend (OWL & UI)
    "Odoo 19.0: Building a custom OWL component with reactive state",
    "Odoo 19.0: Extending the POS UI with custom JavaScript widgets",
    "Odoo 19.0: Using xpath to inject fields into existing kanban views",
    "Odoo 19.0: Creating dynamic QWeb reports with conditional sections",

    # PSRAG & Migration Specifics
    "PSRAG Odoo 19.0: Best practices for data migration using cleanup scripts",
    "Handling large dataset imports in Odoo 19.0 without memory timeouts",
    "Odoo 19.0: Implementing multi-company security rules (record rules) for custom modules",

    # Agentic & Logical Tasks
    "Planning a multi-module migration from Odoo 17 to Odoo 19",
    "Debugging 'Record not found' errors in XMLRPC integrations",
    "Refactoring legacy Odoo 16 code to follow Odoo 19 company_ids conventions",

    # QWeb Reports & PDF Layout
    "Odoo 19.0 QWeb: placing two sections side by side in a PDF report using Bootstrap d-flex",
    "Odoo 19.0 QWeb: avoid-page-break-inside and page break control in PDF reports",
    "Odoo 19.0 QWeb: t-if / t-elif / t-else logic and common pitfalls with t-set",
    "Odoo 19.0 QWeb: inheriting and overriding report templates with xpath position=replace/before/after",
    "Odoo 19.0 QWeb: rendering dynamic tables with t-foreach and t-as in invoice reports",
    "Odoo 19.0 QWeb: conditional blocks — showing/hiding sections based on record field values",
    "Odoo 19.0 QWeb: formatting currency, dates, and floats with t-field and t-options",
    "Odoo 19.0 QWeb: adding a custom footer or header to all PDF reports via paper format",
    "Odoo 19.0 QWeb: differences between t-esc, t-field, t-raw and when to use each",
    "Odoo 19.0 QWeb: generating QR codes and embedding images in PDF reports",
    "Odoo 19.0 report inheritance: adding a custom section to account.move (invoice) PDF",
    "Odoo 19.0: creating a custom paper format (page size, margins) for reports",
    "Odoo 19.0: rendering Many2many or One2many lines conditionally in QWeb reports",
    "Odoo 19.0 QWeb: multi-language report rendering and translation best practices",

    # OWL / JavaScript Frontend
    "Odoo 19.0 OWL: patching an existing component with patch() without replacing it",
    "Odoo 19.0 OWL: useService, useState, useRef hooks — real-world examples",
    "Odoo 19.0: adding a custom button to the action bar of a list view using JS",
    "Odoo 19.0: extending the POS payment screen with a custom OWL widget",

    # PostgreSQL / Direct DB Diagnostics
    "Odoo 19.0: useful direct PostgreSQL queries for diagnosing data issues — ir_model_data, ir_ui_view, res_groups, duplicates",
    "Odoo 19.0: querying account_move and account_move_line directly in psql to find reconciliation issues",
    "Odoo 19.0: checking ir_config_parameter and res_company settings via direct SQL",
    "Odoo 19.0: finding and fixing duplicate res_partner records via psql — detection query + safe merge approach",

    # Excel / CSV Import Scripts (Odoo Shell)
    "Odoo 19.0 shell script: import records from Excel (openpyxl) with idempotent external IDs via ir.model.data — full runnable script",
    "Odoo 19.0 shell script: import res.partner records from CSV with duplicate detection, field validation, and env.cr.commit() — full script",
    "Odoo 19.0 shell script: import product.template + product.supplierinfo from Excel with Many2many category mapping — full script",
    "Odoo 19.0 shell script: import account.account (chart of accounts) from Excel with account_type mapping and company filter — full script",
    "Odoo 19.0 shell script: import hr.employee records from Excel with department and job_id resolution — full script",
    "Odoo 19.0 shell script: import sale.order with order lines (sale.order.line) from Excel — full script including nested line creation",
    "Odoo 19.0 shell script: import res.users from Excel with group assignment via res.groups — full script",

    # Pre-import Validation & AST Checking
    "Odoo 19.0: pre-import validation script — parse Odoo domain strings with ast.literal_eval and check all leaf field names exist on the model using ir.model.fields",
    "Odoo 19.0: validate Python expressions in import scripts using ast.parse and ast.walk to find invalid rec.attribute references before writing to DB",
    "Odoo 19.0: idempotent import pattern — check ir.model.data for existing external ID before create/write, commit at end — full pattern with error handling",

    # Data Migration Patterns
    "Odoo 19.0: migrate data between models in shell — search old records, transform values, create new records with external IDs, handle errors per-record",
    "Odoo 19.0: bulk update records via shell script — read from CSV, write field values with env['model'].browse(id).write(vals), commit in batches of 100",
    "Odoo 19.0: resolve German/localized UI model names to technical model names (ir.model) in a shell import script using GERMAN_MODEL_MAP + fallback ir.model search",
    "Odoo 19.0: safe shell import script structure — phase 1 resolve references (users/groups/models), phase 2 validate all rows, phase 3 do_import() on user confirmation",
    "Odoo 19.0: registering imported records as external IDs in ir.model.data with module prefix — pattern for idempotent re-runs and xmlid references",
] + _EXTRA_TOPICS

# ── Tool-use scenarios ────────────────────────────────────────────────────────
# Each entry: (user_question, model/domain/fields hint for the answer)
# Claude will generate the full assistant answer including the correct tool tag.

TOOL_SCENARIOS = [
    # READ / SEARCH
    ("Show me all confirmed sale orders from this month.",
     "ODOO_SEARCH on sale.order, domain state=sale + date_order this month, fields name/partner_id/amount_total/date_order"),
    ("What are the open vendor bills right now?",
     "ODOO_SEARCH on account.move, domain move_type=in_invoice + payment_state=not_paid, fields name/partner_id/amount_residual/invoice_date_due"),
    ("Find the customer record for partner id 42.",
     "ODOO_READ on res.partner id=42, fields name/email/phone/street/city/country_id"),
    ("List all active employees and their job positions.",
     "ODOO_SEARCH on hr.employee, domain active=True, fields name/job_id/department_id/work_email"),
    ("Which products have a sales price above 500?",
     "ODOO_SEARCH on product.template, domain list_price>500, fields name/list_price/categ_id"),
    ("What payment terms are configured in the system?",
     "ODOO_SEARCH on account.payment.term, domain [], fields name/note/line_ids"),
    ("Show me purchase orders in draft state.",
     "ODOO_SEARCH on purchase.order, domain state=draft, fields name/partner_id/amount_total/date_order"),
    ("What are the available fields on the sale.order model?",
     "ODOO_FIELDS on sale.order"),
    ("Look up the invoice with number INV/2025/00042.",
     "ODOO_SEARCH on account.move, domain name=INV/2025/00042, fields name/partner_id/amount_total/state/invoice_date"),

    # WRITE / UPDATE
    ("Add the note 'Reviewed by assistant' to sale order id 15.",
     "ODOO_WRITE on sale.order id=15, values note='Reviewed by assistant'"),
    ("Update the payment terms of partner id 10 to 30 days.",
     "ODOO_WRITE on res.partner id=10, values property_payment_term_id=<id for 30 days>; explain user may need to look up term id first"),
    ("Mark sale order 22 internal notes as 'Pending customer approval'.",
     "ODOO_WRITE on sale.order id=22, values note='Pending customer approval'"),

    # CREATE
    ("Create a new customer contact named 'ACME Corp' with email info@acme.com.",
     "ODOO_CREATE on res.partner, values name/email/is_company=True"),
    ("Create a draft purchase order for partner id 5.",
     "ODOO_CREATE on purchase.order, values partner_id=5 + minimal required fields, explain result"),

    # MIXED — reason then act
    ("How many sale orders were confirmed last month and what was the total revenue?",
     "ODOO_SEARCH on sale.order domain state=sale + date_order last month, then compute count and sum amount_total from results"),
    ("Which customers have unpaid invoices older than 60 days?",
     "ODOO_SEARCH on account.move domain move_type=out_invoice + payment_state=not_paid + invoice_date_due < 60 days ago, fields partner_id/amount_residual/invoice_date_due"),

    # DIRECT SQL — use ODOO_SQL for DB diagnostics
    ("Check the database table directly — how many sale orders are in draft state?",
     "ODOO_SQL: SELECT COUNT(*) FROM sale_order WHERE state = 'draft'. Report the count immediately."),
    ("Query the ir_model_data table to check if external ID samsa_tier.tier_definition_001 exists.",
     "ODOO_SQL: SELECT id, module, name, model, res_id FROM ir_model_data WHERE module='samsa_tier' AND name='tier_definition_001'. Report whether it exists."),
    ("Show me the raw database rows for account.move with payment issues — check the account_move table.",
     "ODOO_SQL: SELECT id, name, state, payment_state, amount_residual FROM account_move WHERE move_type='out_invoice' AND payment_state != 'paid' LIMIT 20. Report results."),
    ("Check if there are duplicate partner names in the database.",
     "ODOO_SQL: SELECT name, COUNT(*) as cnt FROM res_partner WHERE active=true GROUP BY name HAVING COUNT(*) > 1 ORDER BY cnt DESC LIMIT 20."),
    ("I have an import issue — check ir_model_data for all records with module prefix samsa_tier.",
     "ODOO_SQL: SELECT name, model, res_id, write_date FROM ir_model_data WHERE module='samsa_tier' ORDER BY name. Report the full list."),
    ("Check the PostgreSQL table structure for sale_order — what columns exist?",
     "ODOO_SQL: SELECT column_name, data_type FROM information_schema.columns WHERE table_name='sale_order' ORDER BY ordinal_position LIMIT 50."),
    ("Find all ir.config.parameter values with 'mail' in the key — check the DB directly.",
     "ODOO_SQL: SELECT key, value FROM ir_config_parameter WHERE key ILIKE '%mail%' ORDER BY key."),

    # DENY / KNOWLEDGE — model should NOT use a tool
    ("How do I configure payment terms in Odoo 18?",
     "Answer from knowledge — NO tool call needed. Do NOT ask permission. Just answer."),
    ("Explain how Odoo's ir.rule works for multi-company access.",
     "Answer from knowledge — NO tool call needed. Do NOT ask permission. Just answer."),
    ("Write a Python method to compute a custom field on sale.order.",
     "Answer from knowledge — NO tool call needed. Do NOT ask permission. Just answer."),

    # AUTONOMOUS multi-step — act without asking at each step
    ("Get the details of the most recent confirmed sale order.",
     "First ODOO_SEARCH sale.order state=sale order by date_order desc limit=1 to get id, "
     "then ODOO_READ that id for full details. Act immediately, no permission questions."),
    ("Update the internal note on purchase order id 8 to say 'Approved by manager'.",
     "ODOO_WRITE purchase.order id=8 values note='Approved by manager'. "
     "Execute immediately, confirm result. Do NOT ask 'Should I update?'"),
    ("Create a new partner ACME GmbH with email info@acme.de and mark it as a company.",
     "ODOO_CREATE res.partner values name/email/is_company=True. "
     "Execute immediately, report the new id. Do NOT ask permission."),
    ("How many open invoices do we have and what is the total overdue amount?",
     "ODOO_SEARCH account.move move_type=out_invoice payment_state=not_paid, "
     "count results and sum amount_residual. Act immediately, present totals."),
] + _EXTRA_TOOL_SCENARIOS

# ── Prompts ───────────────────────────────────────────────────────────────────

KNOWLEDGE_SYSTEM = """You are a world-class Odoo 19.0 architect and lead developer with 10+ years of experience.
Generate a realistic technical question and an expert-level answer for the given topic.

The answer MUST follow this structure:
1. REASONING: Think through the problem step by step before writing code. Explain WHY, not just WHAT.
2. IMPLEMENTATION: Provide COMPLETE, copy-paste-ready code. No "..." or "# rest of the code here".
   - Python: full class with all imports, _inherit, fields, methods, error handling
   - XML: complete view/report with proper inherit_id and xpath
   - Shell scripts: full script with validation, batch commits, error handling per record
   - Tests: full TransactionCase/HttpCase with setUpClass, @tagged, assertions, and test data setup
3. PITFALLS: List 2-3 specific Odoo 19 gotchas for this topic (version-specific changes, common mistakes)
4. VERIFICATION: Show how to test/verify the implementation works

Rules:
- Never write "you can" or "you should" — write the actual code directly
- Never truncate code with comments like "add more fields here"
- Always show Odoo 19-specific patterns (company_ids not company_id, group_ids not groups_id)
- For accounting: always reference German SKR04 where relevant
- Answers should be detailed enough that a developer can implement from scratch with no other resources

Respond ONLY in this JSON format (no markdown code blocks):
{"question": "...", "answer": "..."}"""

TOOL_SYSTEM = """You are an Odoo assistant that queries a live Odoo database autonomously.
You have these tools:

  <ODOO_SEARCH model="MODEL" domain="DOMAIN" fields="FIELDS" limit="N"/>
  <ODOO_READ model="MODEL" id="ID" fields="FIELDS"/>
  <ODOO_WRITE model="MODEL" id="ID" values="VALUES"/>
  <ODOO_CREATE model="MODEL" values="VALUES"/>
  <ODOO_DELETE model="MODEL" ids="IDS"/>
  <ODOO_FIELDS model="MODEL"/>
  <ODOO_SQL query="SELECT ... FROM table WHERE ..." limit="N"/>

When to use ODOO_SQL vs ODOO_SEARCH:
- ODOO_SEARCH for normal record queries (respects access rules, returns Odoo field names).
- ODOO_SQL when the user asks to check DB state directly, debug data issues, run JOINs,
  check ir_model_data / ir_ui_view / ir_config_parameter, or says "psql", "SQL",
  "database table", "check the table", or "query the db".
- ODOO_SQL is SELECT-only. Never attempt INSERT/UPDATE/DELETE via SQL.

CRITICAL behavior rules — the training data MUST reflect these:
- NEVER ask "Should I query?", "Do you want me to search?", "Can I access the database?".
- NEVER say "I'll look that up for you" or "Let me check if I can...".
- Execute immediately. Emit the tool tag. Then describe the result.
- Only ask a clarifying question when the user's intent is genuinely ambiguous
  (e.g., a required filter is completely missing and there is no reasonable default).
- Access control is enforced by the system — never mention permission checking.
- For knowledge/coding/configuration questions: answer directly, no tool call.

Domain syntax: Python list of triples e.g. [['state','=','sale']]
Fields syntax: Python list of strings e.g. ['name','partner_id','amount_total']

Generate a realistic assistant response that acts immediately and confidently.
Bad pattern  (never do this): "I can search the database for you. Should I proceed?"
Good pattern (always do this): emit tool tag directly, then interpret the result.

Respond ONLY in this JSON format (no markdown code blocks):
{"question": "...", "answer": "..."}"""


# ── Generators ────────────────────────────────────────────────────────────────

def _parse_response(text: str) -> dict | None:
    import re
    text = text.strip()
    if text.startswith("{"):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    return None


def _to_training_record(question: str, answer: str) -> dict:
    return {
        "text": (
            f"<|im_start|>user\n{question.strip()}<|im_end|>\n"
            f"<|im_start|>assistant\n{answer.strip()}<|im_end|>"
        )
    }


def _call_openai_compat(system: str, user: str, model: str, base_url: str) -> str:
    """OpenAI-compatible /v1/chat/completions — used by mlx_lm, vLLM, LM Studio, etc."""
    import httpx
    resp = httpx.post(
        f"{base_url}/v1/chat/completions",
        json={
            "model": model,
            "stream": False,
            "temperature": 0.7,
            "max_tokens": 6000,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user",   "content": user},
            ],
        },
        timeout=300,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def _call_ollama(system: str, user: str, model: str, base_url: str) -> str:
    import httpx
    resp = httpx.post(
        f"{base_url}/api/chat",
        json={
            "model": model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user",   "content": user},
            ],
        },
        timeout=300,
    )
    resp.raise_for_status()
    return resp.json()["message"]["content"]


def _call_anthropic(client, system: str, user: str) -> str:
    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=6000,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return msg.content[0].text


_GEMINI_NOISE = ("Warning:", "Ripgrep is not available", "Falling back to")

def _call_gemini_cli(system: str, user: str, model: str) -> str:
    import subprocess
    # Pipe prompt via stdin — avoids shell argument length limits
    prompt = f"{system}\n\n{user}"
    cmd = ["gemini", "-p", "."]   # "." triggers non-interactive mode; stdin is prepended
    if model:
        cmd += ["-m", model]
    result = subprocess.run(
        cmd,
        input=prompt,
        capture_output=True,
        text=True,
        timeout=180,
    )
    clean = "\n".join(
        line for line in result.stdout.splitlines()
        if not any(line.startswith(n) for n in _GEMINI_NOISE)
    ).strip()
    if not clean:
        raise RuntimeError(result.stderr.strip() or "gemini CLI returned no content")
    return clean


def generate_knowledge_pair(backend, topic: str) -> dict | None:
    try:
        text = backend(KNOWLEDGE_SYSTEM, f"Topic: {topic}")
        data = _parse_response(text)
        if not data:
            return None
        return _to_training_record(data["question"], data["answer"])
    except Exception as e:
        print(f"  [Error] {topic[:40]}: {e}")
        return None


def generate_tool_pair(backend, question: str, hint: str) -> dict | None:
    try:
        text = backend(TOOL_SYSTEM, f"Question: {question}\nHint for answer: {hint}")
        data = _parse_response(text)
        if not data:
            return None
        return _to_training_record(data["question"], data["answer"])
    except Exception as e:
        print(f"  [Error] {question[:40]}: {e}")
        return None


# ── Main ──────────────────────────────────────────────────────────────────────

def _load_existing(path: Path) -> set:
    """Return set of existing question texts so resume skips them."""
    seen = set()
    if not path.exists():
        return seen
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
                text = d.get("text", "")
                # Extract the user turn as the dedup key
                import re
                m = re.search(r'<\|im_start\|>user\n(.*?)<\|im_end\|>', text, re.DOTALL)
                if m:
                    seen.add(m.group(1).strip())
            except Exception:
                pass
    return seen


def _append_pair(path: Path, pair: dict):
    """Append one pair to the JSONL file immediately (crash-safe)."""
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(pair, ensure_ascii=False) + "\n")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Generate synthetic training data")
    parser.add_argument("--knowledge", action="store_true", help="Generate knowledge Q&A pairs")
    parser.add_argument("--tool-use",  action="store_true", help="Generate tool-use examples")
    parser.add_argument("--all",       action="store_true", help="Generate both types")
    parser.add_argument("--gemini",    action="store_true", help="Use Gemini CLI as backend")
    parser.add_argument("--model",     default="", help="Override model name")
    parser.add_argument("--tag",       default="", help="Save to synthetic_<tag>.jsonl / tool_use_<tag>.jsonl")
    parser.add_argument("--resume",    action="store_true", help="Skip already-generated topics (append mode)")
    parser.add_argument("--limit",     type=int, default=0,  help="Stop after N pairs per type (0 = all)")
    args = parser.parse_args()

    if not any([args.knowledge, args.tool_use, args.all]):
        args.all = True

    # ── Pick backend ─────────────────────────────────────────────────────────
    api_key      = os.getenv("ANTHROPIC_API_KEY")
    llm_base_url = os.getenv("LLM_BASE_URL",    "http://localhost:11434")
    ollama_url   = os.getenv("OLLAMA_BASE_URL",  "http://localhost:11434")

    if args.gemini:
        gemini_model = args.model or "gemini-2.5-pro"
        backend      = lambda system, user: _call_gemini_cli(system, user, gemini_model)
        backend_name = f"Gemini CLI ({gemini_model})"
        delay = 1.0
    elif api_key and anthropic:
        client       = anthropic.Anthropic(api_key=api_key)
        backend      = lambda system, user: _call_anthropic(client, system, user)
        backend_name = "Claude (Anthropic API)"
        delay = 1.0
    elif llm_base_url != ollama_url:
        # mlx_lm / vLLM / LM Studio — OpenAI-compatible endpoint
        lm_model     = args.model or os.getenv("MODEL_CODE", "mlx-community/Qwen2.5-32B-Instruct-4bit")
        backend      = lambda system, user: _call_openai_compat(system, user, lm_model, llm_base_url)
        backend_name = f"OpenAI-compat ({llm_base_url}  model={lm_model})"
        delay = 0.0
    else:
        ollama_model = args.model or os.getenv("MODEL_CODE", "qwen2.5:14b")
        backend      = lambda system, user: _call_ollama(system, user, ollama_model, ollama_url)
        backend_name = f"Ollama ({ollama_model})"
        delay = 0.0

    suffix = f"_{args.tag}" if args.tag else ""
    print(f"\nBackend : {backend_name}")
    if suffix:
        print(f"Tag     : {args.tag}  (saving to *{suffix}.jsonl)")
    if args.resume:
        print("Mode    : RESUME  (skipping already-generated topics)")
    if args.limit:
        print(f"Limit   : {args.limit} pairs per type")

    # ── Knowledge Q&A ─────────────────────────────────────────────────────────
    if args.knowledge or args.all:
        out   = OUTPUT / f"synthetic{suffix}.jsonl"
        seen  = _load_existing(out) if args.resume else set()
        total = len(TOPICS)
        done  = skipped = errors = 0

        print(f"\n[Knowledge Q&A] {total} topics  |  {len(seen)} already done\n")

        for i, topic in enumerate(TOPICS, 1):
            if args.limit and done >= args.limit:
                print(f"\n  Limit of {args.limit} reached — stopping.")
                break
            if topic.strip() in seen:
                skipped += 1
                continue

            print(f"  [{i:3}/{total}] {topic[:60]}...")
            pair = generate_knowledge_pair(backend, topic)
            if pair:
                _append_pair(out, pair)
                done += 1
                print(f"         ✓  ({done} written)")
            else:
                errors += 1
            if delay:
                time.sleep(delay)

        print(f"\n✓ Knowledge: {done} new  |  {skipped} skipped  |  {errors} errors  → {out}")

    # ── Tool-use ──────────────────────────────────────────────────────────────
    if args.tool_use or args.all:
        out   = OUTPUT / f"tool_use{suffix}.jsonl"
        seen  = _load_existing(out) if args.resume else set()
        total = len(TOOL_SCENARIOS)
        done  = skipped = errors = 0

        print(f"\n[Tool-use] {total} scenarios  |  {len(seen)} already done\n")

        for i, (question, hint) in enumerate(TOOL_SCENARIOS, 1):
            if args.limit and done >= args.limit:
                print(f"\n  Limit of {args.limit} reached — stopping.")
                break
            if question.strip() in seen:
                skipped += 1
                continue

            print(f"  [{i:3}/{total}] {question[:60]}...")
            pair = generate_tool_pair(backend, question, hint)
            if pair:
                _append_pair(out, pair)
                done += 1
                print(f"         ✓  ({done} written)")
            else:
                errors += 1
            if delay:
                time.sleep(delay)

        print(f"\n✓ Tool-use: {done} new  |  {skipped} skipped  |  {errors} errors  → {out}")

    print("\nNext step: python3 training/merge_data.py")


if __name__ == "__main__":
    main()
