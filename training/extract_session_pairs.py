"""
Extract Training Pairs from Real Chat Sessions
===============================================
Converts persisted conversation history (data/sessions/) into ChatML JSONL
that can be merged with the rest of the training data via merge_data.py.

Output: ai_psrag/training/data/chat_sessions.jsonl

Usage:
    python3 ai_psrag/training/extract_session_pairs.py [--min-len N] [--dry-run]

Quality filters applied:
  - Assistant response must be at least --min-len characters (default 80)
  - Skips error responses: "[ERROR]", "Something went wrong", "Service temporarily unavailable"
  - Skips WhatsApp context-dump messages (start with "=== Recent group chat")
  - Skips escalation trigger messages ("I've connected you with our support team")
  - Skips blank turns

Each (human, assistant) pair is extracted with up to 2 prior exchanges as
system context so the model sees realistic multi-turn patterns.

Language detection uses stop-word heuristics — no external library required.
A balance warning is printed if any single language exceeds 80% of all pairs.
"""

import json
import sys
import argparse
from collections import defaultdict
from pathlib import Path

BASE     = Path(__file__).parent.parent
DATA_DIR = BASE / "data" / "sessions"
OUT_DIR  = Path(__file__).parent / "data"
OUT_FILE = OUT_DIR / "chat_sessions.jsonl"

_ERROR_PREFIXES = (
    "[error]",
    "something went wrong",
    "service temporarily unavailable",
    "could not create support ticket",
    "i've connected you with our support team",
)

_SKIP_USER_PREFIXES = (
    "=== recent group chat",
)

# ── Lightweight stop-word language detector ───────────────────────────────────
# Each entry: (language_code, language_name, set_of_stopwords)
# Words chosen to be highly language-specific and common in business chat.
_LANG_STOPWORDS = [
    ("de", "German",     {"ich", "Sie", "ist", "das", "die", "der", "und", "ein",
                          "eine", "nicht", "aber", "wie", "kann", "bitte", "haben",
                          "auch", "noch", "schon", "beim", "wäre", "wenn", "muss"}),
    ("fr", "French",     {"je", "vous", "est", "les", "des", "une", "pas", "pour",
                          "sur", "avec", "mais", "dans", "que", "qui", "sont",
                          "nous", "pouvez", "merci", "bonjour", "comment", "bien"}),
    ("es", "Spanish",    {"yo", "usted", "está", "los", "las", "una", "para", "con",
                          "pero", "que", "como", "puede", "también", "hola", "gracias",
                          "tengo", "necesito", "factura", "pedido", "cliente"}),
    ("it", "Italian",    {"sono", "una", "per", "con", "non", "che", "come", "anche",
                          "questa", "questo", "hai", "siamo", "puoi", "grazie",
                          "ciao", "buongiorno", "ordine", "fattura", "cliente"}),
    ("nl", "Dutch",      {"ik", "een", "het", "niet", "maar", "ook", "voor", "van",
                          "met", "dat", "zijn", "heeft", "kan", "hoe", "bedankt",
                          "goedendag", "order", "factuur", "klant", "hebben"}),
    ("tr", "Turkish",    {"bir", "bu", "için", "ile", "ama", "nasıl", "var", "olan",
                          "değil", "gibi", "daha", "çok", "ben", "merhaba", "teşekkür",
                          "sipariş", "fatura", "müşteri", "ürün", "hesap"}),
    ("pt", "Portuguese", {"eu", "uma", "para", "com", "mas", "que", "como", "também",
                          "não", "isso", "isso", "você", "obrigado", "olá",
                          "pedido", "fatura", "cliente", "produto", "conta"}),
    ("pl", "Polish",     {"jest", "nie", "jak", "ale", "czy", "dla", "przez", "także",
                          "mam", "moje", "zamówienie", "faktura", "klient",
                          "dziękuję", "cześć", "witam", "proszę", "produkt"}),
    ("ro", "Romanian",   {"este", "sunt", "dar", "pentru", "cum", "nu", "că", "și",
                          "din", "acest", "această", "comanda", "factura", "client",
                          "mulțumesc", "bună", "produs", "cont", "avem"}),
    ("cs", "Czech",      {"je", "ale", "jak", "pro", "není", "jsem", "také", "tento",
                          "objednávka", "faktura", "zákazník", "díky", "dobrý",
                          "prosím", "produkt", "účet", "máme"}),
    ("hu", "Hungarian",  {"van", "egy", "nem", "de", "hogy", "mint", "ami", "meg",
                          "rendelés", "számla", "ügyfél", "köszönöm", "sziasztok",
                          "termék", "fiók", "kérem", "hogyan"}),
    ("sv", "Swedish",    {"är", "ett", "inte", "men", "som", "för", "med", "det",
                          "beställning", "faktura", "kund", "tack", "hej",
                          "produkt", "konto", "kan", "hur"}),
    ("da", "Danish",     {"er", "en", "ikke", "men", "som", "for", "med", "det",
                          "bestilling", "faktura", "kunde", "tak", "hej",
                          "produkt", "konto", "kan", "hvordan"}),
    ("fi", "Finnish",    {"on", "ei", "mutta", "kuin", "myös", "että", "tilaus",
                          "lasku", "asiakas", "kiitos", "hei", "tuote",
                          "tili", "voidaan", "kuinka"}),
    ("en", "English",    {"the", "is", "are", "and", "for", "with", "this", "that",
                          "how", "can", "have", "not", "but", "your", "our",
                          "order", "invoice", "customer", "product", "account",
                          "please", "hello", "thanks", "need", "want"}),
]


def detect_language(text: str) -> tuple[str, str]:
    """Return (lang_code, lang_name) for the best-matching language.
    Falls back to ('en', 'English') when no strong signal is found."""
    words = set(text.lower().split())
    best_code, best_name, best_score = "en", "English", 0
    for code, name, stopwords in _LANG_STOPWORDS:
        score = len(words & stopwords)
        if score > best_score:
            best_code, best_name, best_score = code, name, score
    return best_code, best_name


# ─────────────────────────────────────────────────────────────────────────────

def _is_bad_response(text: str) -> bool:
    lower = text.lower().strip()
    return any(lower.startswith(p) for p in _ERROR_PREFIXES)


def _is_bad_question(text: str) -> bool:
    lower = text.lower().strip()
    return any(lower.startswith(p) for p in _SKIP_USER_PREFIXES)


def _to_chatml(question: str, answer: str, context: list) -> str:
    """Build ChatML text. context is [(human, assistant), ...] of prior turns."""
    parts = []
    for q, a in context:
        parts.append(f"<|im_start|>user\n{q}<|im_end|>")
        parts.append(f"<|im_start|>assistant\n{a}<|im_end|>")
    parts.append(f"<|im_start|>user\n{question}<|im_end|>")
    parts.append(f"<|im_start|>assistant\n{answer}<|im_end|>")
    return "\n".join(parts)


def extract_pairs(messages: list, min_len: int, context_window: int = 2) -> list[dict]:
    """Convert a flat [(role, content), ...] list into training examples."""
    pairs  = []
    turns  = []

    i = 0
    while i < len(messages) - 1:
        role, content = messages[i]
        if role != "human":
            i += 1
            continue
        next_role, next_content = messages[i + 1]
        if next_role != "assistant":
            i += 1
            continue

        question = content.strip()
        answer   = next_content.strip()

        if (
            len(answer) >= min_len
            and not _is_bad_response(answer)
            and not _is_bad_question(question)
            and question
        ):
            ctx  = turns[-context_window:] if context_window else []
            text = _to_chatml(question, answer, ctx)
            lang_code, lang_name = detect_language(question + " " + answer)
            pairs.append({"text": text, "_lang": lang_code, "_lang_name": lang_name})
            turns.append((question, answer))

        i += 2

    return pairs


def load_session_file(path: Path) -> list:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [[e[0], e[1]] for e in data] if data else []
    except Exception:
        return []


def load_archives_file(path: Path) -> list:
    try:
        archives = json.loads(path.read_text(encoding="utf-8"))
        return [a["messages"] for a in archives if a.get("messages")]
    except Exception:
        return []


def main():
    parser = argparse.ArgumentParser(description="Extract session pairs for fine-tuning")
    parser.add_argument("--min-len", type=int, default=80,  help="Min assistant response length (default 80)")
    parser.add_argument("--context", type=int, default=2,   help="Prior turns included as context (default 2)")
    parser.add_argument("--dry-run", action="store_true",   help="Print stats without writing output")
    args = parser.parse_args()

    if not DATA_DIR.exists():
        print(f"No session directory found at {DATA_DIR}")
        sys.exit(0)

    all_pairs  = []
    file_stats = []
    lang_counts: dict = defaultdict(lambda: {"name": "", "count": 0})

    for session_file in sorted(DATA_DIR.glob("*.json")):
        if session_file.name.endswith("_archives.json"):
            continue

        login    = session_file.stem
        messages = load_session_file(session_file)
        pairs    = extract_pairs(messages, args.min_len, args.context)
        all_pairs.extend(pairs)
        file_stats.append((login, "current", len(pairs)))

        archives_file = DATA_DIR / f"{login}_archives.json"
        for idx, archived_messages in enumerate(load_archives_file(archives_file)):
            ap = extract_pairs(archived_messages, args.min_len, args.context)
            all_pairs.extend(ap)
            file_stats.append((login, f"archive[{idx}]", len(ap)))

    # Tally language distribution
    for p in all_pairs:
        code = p["_lang"]
        lang_counts[code]["name"]   = p["_lang_name"]
        lang_counts[code]["count"] += 1

    total = len(all_pairs)

    print(f"\nChat session extraction\n{'─'*40}")
    for login, src, count in file_stats:
        if count:
            print(f"  {login:<30} {src:<12}  {count:>3} pairs")

    print(f"\n  Total extracted: {total} pairs")

    if total:
        print(f"\nLanguage distribution\n{'─'*40}")
        for code, info in sorted(lang_counts.items(), key=lambda x: -x[1]["count"]):
            pct = info["count"] / total * 100
            bar = "█" * int(pct / 4)
            print(f"  {info['name']:<12} {code}  {info['count']:>4}  ({pct:5.1f}%)  {bar}")

        dominant = max(lang_counts.values(), key=lambda x: x["count"])
        if dominant["count"] / total > 0.80:
            print(
                f"\n  ⚠  Warning: {dominant['name']} makes up >{dominant['count']/total*100:.0f}% of pairs."
                f"\n     Fine-tuning on imbalanced data may degrade the model's other languages."
                f"\n     Consider generating synthetic examples in the underrepresented languages."
            )

    if args.dry_run or total == 0:
        if total == 0:
            print("  Nothing to write.")
        return

    # Strip internal language tags before writing
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        for p in all_pairs:
            f.write(json.dumps({"text": p["text"]}, ensure_ascii=False) + "\n")

    print(f"\n  Written to: {OUT_FILE}")
    print("\nNext step:")
    print("  python3 ai_psrag/training/merge_data.py")


if __name__ == "__main__":
    main()