"""
JSON-RPC Tool Training Pairs Generator
=======================================
Connects to the live Odoo DB and generates synthetic training pairs
that teach the model to use JSONRPC_SEARCH and JSONRPC_FIELDS tools.

Each pair shows the complete agentic loop:
  1. User question about live data
  2. Model emits the correct tool tag
  3. Real tool result (fetched from the live DB)
  4. Model's final answer based on the real data

Output:
    ai_psrag/training/data/jsonrpc_tool_pairs.jsonl

Usage:
    python3 ai_psrag/training/extract_jsonrpc_pairs.py
"""

import json
import os
import sys
from pathlib import Path

BASE = Path(__file__).parent.parent.parent
sys.path.insert(0, str(BASE))

from dotenv import load_dotenv
load_dotenv(BASE / "ai_psrag" / ".env")

from ai_psrag.config import ODOO_URL, ODOO_DB
from ai_psrag.odoo_gateway import authenticate, search_read, get_fields

OUTPUT_FILE = BASE / "ai_psrag/training/data/jsonrpc_tool_pairs.jsonl"

# Models to generate field-query pairs for
FIELD_MODELS = [
    "sale.order",
    "sale.order.line",
    "account.move",
    "account.move.line",
    "account.account",
    "res.partner",
    "res.users",
    "product.template",
    "product.product",
    "stock.picking",
    "stock.move",
    "purchase.order",
    "purchase.order.line",
    "project.task",
    "project.project",
    "hr.employee",
    "helpdesk.ticket",
    "mrp.production",
    "crm.lead",
    "account.tax",
    "ir.config_parameter",
    "ir.module.module",
    "res.company",
]

# Search queries — (model, domain, fields, limit, de_question, de_description)
SEARCH_QUERIES = [
    (
        "ir.module.module",
        "[['state','=','installed']]",
        "['name','shortdesc','author']",
        200,
        "Welche Odoo-Module sind aktuell installiert?",
        "liste alle installierten Module mit Name und Kurzbeschreibung auf",
    ),
    (
        "ir.module.module",
        "[['state','=','installed'],['name','like','account']]",
        "['name','shortdesc']",
        50,
        "Welche Buchhaltungs-Module sind installiert?",
        "filtere nach Modulen, die 'account' im Namen enthalten",
    ),
    (
        "ir.config_parameter",
        "[]",
        "['key','value']",
        80,
        "Was sind die aktuellen Systemkonfigurationsparameter (ir.config_parameter)?",
        "liste die Systemparameter mit Key und Value auf",
    ),
    (
        "res.company",
        "[]",
        "['name','currency_id','country_id','vat']",
        10,
        "Welche Unternehmen sind in dieser Odoo-Instanz konfiguriert?",
        "zeige alle Unternehmen mit Name, Währung, Land und Steuernummer",
    ),
    (
        "res.users",
        "[['active','=',True],['share','=',False]]",
        "['name','login','group_ids']",
        50,
        "Welche internen Benutzer gibt es in der Datenbank?",
        "liste aktive interne Benutzer (kein Portal/öffentlich) auf",
    ),
    (
        "account.tax",
        "[['active','=',True],['type_tax_use','=','sale']]",
        "['name','amount','amount_type','tax_group_id']",
        30,
        "Welche Ausgangssteuer-Sätze sind konfiguriert?",
        "suche aktive Umsatzsteuern (type_tax_use='sale') mit Betrag und Typ",
    ),
    (
        "account.account",
        "[['deprecated','=',False],['account_type','=','asset_current']]",
        "['code','name','account_type']",
        30,
        "Welche Umlaufvermögens-Konten (asset_current) existieren im Kontenplan?",
        "suche nicht-veraltete Konten vom Typ 'asset_current'",
    ),
    (
        "product.template",
        "[['active','=',True],['sale_ok','=',True]]",
        "['name','type','list_price','categ_id']",
        20,
        "Welche Produkte können verkauft werden?",
        "suche aktive Produkte mit sale_ok=True und zeige Name, Typ und Listenpreis",
    ),
    (
        "res.partner",
        "[['is_company','=',True],['active','=',True]]",
        "['name','country_id','vat','email']",
        20,
        "Welche Firmen-Partner sind in der Datenbank?",
        "suche aktive Partner die Unternehmen sind (is_company=True)",
    ),
    (
        "sale.order",
        "[['state','=','draft']]",
        "['name','partner_id','amount_total','date_order']",
        15,
        "Welche Angebote (Entwurf) gibt es gerade?",
        "suche Verkaufsaufträge im Status 'draft' (Angebot)",
    ),
    (
        "account.move",
        "[['move_type','=','out_invoice'],['payment_state','!=','paid']]",
        "['name','partner_id','amount_residual','invoice_date_due']",
        15,
        "Welche offenen Ausgangsrechnungen sind noch nicht bezahlt?",
        "suche Ausgangsrechnungen mit austehendem Betrag",
    ),
    (
        "stock.picking",
        "[['state','in',['confirmed','assigned']]]",
        "['name','partner_id','picking_type_id','scheduled_date']",
        15,
        "Welche Lagerlieferungen stehen noch aus?",
        "suche bestätigte oder bereitgestellte Lieferungen (stock.picking)",
    ),
]


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def fmt_fields_result(model: str, all_fields: dict) -> str:
    lines = [f"[JSONRPC_FIELDS {model}: {len(all_fields)} fields]"]
    for name, info in sorted(all_fields.items()):
        req = " *" if info.get('required') else ""
        lines.append(f"  {name}: {info.get('type')}{req} — {info.get('string')}")
    return "\n".join(lines)


def fmt_search_result(model: str, records: list) -> str:
    if not records:
        return f"[JSONRPC_SEARCH {model}: no records found]"
    return (
        f"[JSONRPC_SEARCH {model}: {len(records)} record(s)]\n"
        + json.dumps(records, ensure_ascii=False, default=str)
    )


def make_pair(question: str, tool_tag: str, tool_result: str, final_answer: str) -> dict:
    assistant_turn = f"{tool_tag}\n\n{tool_result}\n\n{final_answer}"
    return {
        "text": (
            f"<|im_start|>user\n{question.strip()}<|im_end|>\n"
            f"<|im_start|>assistant\n{assistant_turn.strip()}<|im_end|>"
        )
    }


# ---------------------------------------------------------------------------
# Pair generators
# ---------------------------------------------------------------------------

def generate_fields_pairs(session, pairs: list):
    """Generate JSONRPC_FIELDS training pairs for each important model."""
    for model in FIELD_MODELS:
        try:
            all_fields = get_fields(session, model)
        except Exception as e:
            print(f"  [skip {model}: {e}]")
            continue

        result_text = fmt_fields_result(model, all_fields)
        required = {n for n, i in all_fields.items() if i.get('required')}
        field_count = len(all_fields)

        # Highlight a few interesting fields for the answer
        notable = {k: v for k, v in all_fields.items()
                   if k in ('name', 'state', 'partner_id', 'amount_total', 'date_order',
                             'currency_id', 'company_id', 'active', 'user_id', 'date',
                             'invoice_date', 'payment_state', 'move_type', 'product_id',
                             'price_unit', 'qty_done', 'product_uom_qty')}

        notable_lines = "\n".join(
            f"- `{n}` ({i.get('type')}): {i.get('string')}"
            for n, i in sorted(notable.items())
            if n in all_fields
        )
        req_lines = ", ".join(f"`{n}`" for n in sorted(required)[:10]) if required else "keine"

        # Pair 1: list all fields
        final = (
            f"Das Modell `{model}` hat {field_count} Felder.\n\n"
            + (f"Ausgewählte Kernfelder:\n{notable_lines}\n\n" if notable_lines else "")
            + f"Pflichtfelder (*): {req_lines}"
        )
        pairs.append(make_pair(
            question=f"Welche Felder hat das Modell `{model}` in Odoo?",
            tool_tag=f'<JSONRPC_FIELDS model="{model}"/>',
            tool_result=result_text,
            final_answer=final,
        ))

        # Pair 2: required fields only
        if required:
            req_detail = "\n".join(
                f"- `{n}` ({all_fields[n].get('type')}): {all_fields[n].get('string')}"
                for n in sorted(required)[:15]
            )
            pairs.append(make_pair(
                question=f"Welche Pflichtfelder hat `{model}`?",
                tool_tag=f'<JSONRPC_FIELDS model="{model}"/>',
                tool_result=result_text,
                final_answer=(
                    f"`{model}` hat {len(required)} Pflichtfeld(er) (mit * markiert):\n\n"
                    + req_detail
                ),
            ))

        print(f"  [{model}] {field_count} fields → {2 if required else 1} pair(s)")


def generate_search_pairs(session, pairs: list):
    """Generate JSONRPC_SEARCH training pairs from predefined query templates."""
    for model, domain, fields, limit, question, description in SEARCH_QUERIES:
        try:
            domain_val = eval(domain)  # safe — these are our own literals
            fields_val = eval(fields)
            records    = search_read(session, model, domain_val, fields_val, limit)
        except Exception as e:
            print(f"  [skip search {model}: {e}]")
            continue

        tool_tag    = f'<JSONRPC_SEARCH model="{model}" domain="{domain}" fields="{fields}" limit="{limit}"/>'
        result_text = fmt_search_result(model, records)
        count       = len(records)

        if count == 0:
            final = f"Die Abfrage auf `{model}` ergab keine Datensätze."
        elif count == 1:
            final = (
                f"Es gibt genau 1 Datensatz in `{model}` der den Kriterien entspricht:\n\n"
                + json.dumps(records[0], ensure_ascii=False, default=str)
            )
        else:
            # Summarise the first few records in readable form
            preview_lines = []
            for r in records[:5]:
                line = "  " + "  |  ".join(
                    f"{k}: {v[1] if isinstance(v, list) and len(v) == 2 else v}"
                    for k, v in r.items()
                    if v is not False and v is not None
                )
                preview_lines.append(line)
            preview = "\n".join(preview_lines)
            final = (
                f"Die Abfrage liefert {count} Datensatz/Datensätze aus `{model}` "
                f"({description}).\n\nErste Einträge:\n{preview}"
                + (f"\n\n… und {count - 5} weitere." if count > 5 else "")
            )

        pairs.append(make_pair(
            question=question,
            tool_tag=tool_tag,
            tool_result=result_text,
            final_answer=final,
        ))
        print(f"  [search {model}] {count} records → 1 pair")


def generate_combined_pairs(session, pairs: list):
    """
    Generate pairs that show FIELDS + SEARCH used together to answer
    a developer question about a model's structure and its live data.
    """
    combined = [
        (
            "sale.order",
            "[['state','in',['draft','sale']]]",
            "['name','state','partner_id','amount_total']",
            5,
            "Erkläre die Struktur von sale.order und zeige mir aktuelle Aufträge.",
        ),
        (
            "account.move",
            "[['move_type','=','out_invoice'],['state','=','posted']]",
            "['name','partner_id','amount_total','payment_state']",
            5,
            "Was ist das Modell account.move und welche gebuchten Ausgangsrechnungen gibt es?",
        ),
        (
            "res.partner",
            "[['is_company','=',True],['active','=',True]]",
            "['name','email','phone','country_id']",
            5,
            "Erkläre res.partner und zeige mir Beispieldaten für Firmen-Partner.",
        ),
    ]

    for model, domain, fields, limit, question in combined:
        try:
            all_fields = get_fields(session, model)
            domain_val = eval(domain)
            fields_val = eval(fields)
            records    = search_read(session, model, domain_val, fields_val, limit)
        except Exception as e:
            print(f"  [skip combined {model}: {e}]")
            continue

        fields_tag  = f'<JSONRPC_FIELDS model="{model}"/>'
        search_tag  = f'<JSONRPC_SEARCH model="{model}" domain="{domain}" fields="{fields}" limit="{limit}"/>'
        fields_res  = fmt_fields_result(model, all_fields)
        search_res  = fmt_search_result(model, records)

        final = (
            f"`{model}` hat {len(all_fields)} Felder insgesamt. "
            f"Die obige Felddefinition zeigt alle verfügbaren Attribute.\n\n"
            f"Aus der Live-Datenbank wurden {len(records)} Datensatz/Datensätze abgerufen, "
            f"die die Struktur und typischen Werte veranschaulichen."
        )

        # Two tool tags in one assistant turn
        assistant_turn = (
            f"{fields_tag}\n\n{fields_res}\n\n"
            f"{search_tag}\n\n{search_res}\n\n"
            f"{final}"
        )
        pairs.append({
            "text": (
                f"<|im_start|>user\n{question.strip()}<|im_end|>\n"
                f"<|im_start|>assistant\n{assistant_turn.strip()}<|im_end|>"
            )
        })
        print(f"  [combined {model}] → 1 pair")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("\n=== JSON-RPC Tool Training Pairs Generator ===")

    user = os.getenv('ODOO_USER', '')
    pwd  = os.getenv('ODOO_PASSWORD', '')
    if not (ODOO_URL and ODOO_DB and user and pwd):
        print("ERROR: Set ODOO_URL, ODOO_DB, ODOO_USER, ODOO_PASSWORD in ai_psrag/.env")
        sys.exit(1)

    print(f"\nConnecting to {ODOO_URL} db={ODOO_DB} ...")
    try:
        session = authenticate(ODOO_URL, ODOO_DB, user, pwd)
        print(f"  Authenticated as uid={session.uid}")
    except Exception as e:
        print(f"ERROR: Authentication failed — {e}")
        sys.exit(1)

    pairs = []

    print("\n[1/3] Generating JSONRPC_FIELDS pairs ...")
    generate_fields_pairs(session, pairs)

    print("\n[2/3] Generating JSONRPC_SEARCH pairs ...")
    generate_search_pairs(session, pairs)

    print("\n[3/3] Generating combined FIELDS+SEARCH pairs ...")
    generate_combined_pairs(session, pairs)

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for p in pairs:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    print(f"\n✓ {len(pairs)} training pairs → {OUTPUT_FILE}")
    print("\nNext step:")
    print("  python3 ai_psrag/training/merge_data.py")


if __name__ == "__main__":
    main()