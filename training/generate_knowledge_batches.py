"""
Knowledge Q&A batch generator for fine-tuning.

Topics from odoo_topics.py are split into fixed slices of BATCH_SIZE.
Run one batch at a time to stay within API rate limits.

Usage:
    python3 training/generate_knowledge_batches.py --batch 2
    python3 training/generate_knowledge_batches.py --batch 2 --resume        # continue interrupted run
    python3 training/generate_knowledge_batches.py --batch 2 --limit 20      # generate only 20 this run
    python3 training/generate_knowledge_batches.py --list                    # show all batches + progress

Backends (auto-detected from .env / environment):
    ANTHROPIC_API_KEY   → Claude API
    LLM_BASE_URL        → OpenAI-compatible endpoint (mlx_lm, vLLM, LM Studio)
    OLLAMA_BASE_URL     → Ollama  (default fallback)
    --gemini            → Gemini CLI
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
load_dotenv(BASE / "ai_psrag" / ".env")

try:
    import anthropic as _anthropic_lib
except ImportError:
    _anthropic_lib = None

from odoo_topics import TOPICS

BATCH_SIZE = 50
OUTPUT = BASE / "ai_psrag" / "training" / "data"
OUTPUT.mkdir(parents=True, exist_ok=True)

SYSTEM = """You are a world-class Odoo 19.0 architect and lead developer with 10+ years of experience.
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


# ── Batch helpers ─────────────────────────────────────────────────────────────

def batch_range(batch_num: int) -> tuple[int, int]:
    start = (batch_num - 1) * BATCH_SIZE
    end   = min(start + BATCH_SIZE, len(TOPICS))
    return start, end


def batch_topics(batch_num: int) -> list[str]:
    s, e = batch_range(batch_num)
    return TOPICS[s:e]


def total_batches() -> int:
    return (len(TOPICS) + BATCH_SIZE - 1) // BATCH_SIZE


def batch_path(batch_num: int) -> Path:
    return OUTPUT / f"batch_k{batch_num}.jsonl"


def count_done(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def append_pair(path: Path, pair: dict):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(pair, ensure_ascii=False) + "\n")


def to_record(question: str, answer: str) -> dict:
    return {
        "text": (
            f"<|im_start|>user\n{question.strip()}<|im_end|>\n"
            f"<|im_start|>assistant\n{answer.strip()}<|im_end|>"
        )
    }


def parse_response(text: str) -> dict | None:
    text = text.strip()
    # Strip markdown code fences (```json ... ``` or ``` ... ```)
    text = re.sub(r'^```(?:json)?\s*', '', text)
    text = re.sub(r'\s*```$', '', text.rstrip())
    text = text.strip()
    # Try direct parse first
    if text.startswith("{"):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
    # Extract first {...} block (handles leading/trailing prose)
    m = re.search(r'\{.*\}', text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group())
        except json.JSONDecodeError:
            pass
    return None


# ── Backends ──────────────────────────────────────────────────────────────────

def _call_anthropic(client, prompt: str) -> str:
    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=6000,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    return msg.content[0].text


def _call_openai_compat(base_url: str, model: str, prompt: str) -> str:
    import httpx
    resp = httpx.post(
        f"{base_url}/v1/chat/completions",
        json={
            "model": model,
            "stream": False,
            "temperature": 0.7,
            "max_tokens": 6000,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user",   "content": prompt},
            ],
        },
        timeout=300,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def _call_ollama(base_url: str, model: str, prompt: str) -> str:
    import httpx
    resp = httpx.post(
        f"{base_url}/api/chat",
        json={
            "model": model,
            "stream": False,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user",   "content": prompt},
            ],
        },
        timeout=300,
    )
    resp.raise_for_status()
    return resp.json()["message"]["content"]


_GEMINI_NOISE = ("Warning:", "Ripgrep is not available", "Falling back to")

def _call_gemini(model: str, prompt: str) -> str:
    import subprocess
    full = f"{SYSTEM}\n\n{prompt}"
    cmd = ["gemini", "-p", "."]
    if model:
        cmd += ["-m", model]
    result = subprocess.run(cmd, input=full, capture_output=True, text=True, timeout=180)
    clean = "\n".join(
        line for line in result.stdout.splitlines()
        if not any(line.startswith(n) for n in _GEMINI_NOISE)
    ).strip()
    if not clean:
        raise RuntimeError(result.stderr.strip() or "gemini returned no content")
    return clean


# ── Main ──────────────────────────────────────────────────────────────────────

def list_batches():
    nb = total_batches()
    print(f"\n{'Batch':<8} {'Range':<12} {'Topics':<8} {'Done':<8} {'File'}")
    print("-" * 60)
    for i in range(1, nb + 1):
        s, e = batch_range(i)
        topics = e - s
        path   = batch_path(i)
        done   = count_done(path)
        status = "complete" if done >= topics else (f"{done}/{topics}" if done else "not started")
        print(f"  k{i:<6} [{s}:{e}]{'':6} {topics:<8} {status:<10} {path.name}")
    print()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch",  type=int, help="Batch number to generate (1, 2, 3 …)")
    parser.add_argument("--list",   action="store_true", help="Show all batches and progress")
    parser.add_argument("--resume", action="store_true", help="Skip already-generated topics")
    parser.add_argument("--limit",  type=int, default=0,  help="Stop after N new pairs (0 = all)")
    parser.add_argument("--gemini", action="store_true",  help="Use Gemini CLI backend")
    parser.add_argument("--model",  default="",           help="Override model name")
    args = parser.parse_args()

    if args.list:
        list_batches()
        return

    if not args.batch:
        parser.error("--batch N is required (or use --list to see progress)")

    nb = total_batches()
    if args.batch < 1 or args.batch > nb:
        parser.error(f"--batch must be 1–{nb} (total batches for {len(TOPICS)} topics)")

    topics = batch_topics(args.batch)
    out    = batch_path(args.batch)

    # ── Pick backend ─────────────────────────────────────────────────────────
    api_key      = os.getenv("ANTHROPIC_API_KEY")
    llm_base_url = os.getenv("LLM_BASE_URL",   "")
    ollama_url   = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

    if args.gemini:
        gmodel  = args.model or "gemini-2.5-pro"
        call    = lambda p: _call_gemini(gmodel, p)
        backend = f"Gemini CLI ({gmodel})"
        delay   = 1.0
    elif api_key and _anthropic_lib:
        client  = _anthropic_lib.Anthropic(api_key=api_key)
        call    = lambda p: _call_anthropic(client, p)
        backend = "Claude API"
        delay   = 1.0
    elif llm_base_url:
        lmodel  = args.model or os.getenv("MODEL_CODE", "mlx-community/Qwen2.5-32B-Instruct-4bit")
        call    = lambda p: _call_openai_compat(llm_base_url, lmodel, p)
        backend = f"OpenAI-compat ({llm_base_url})"
        delay   = 0.0
    else:
        omodel  = args.model or os.getenv("MODEL_CODE", "qwen2.5:14b")
        call    = lambda p: _call_ollama(ollama_url, omodel, p)
        backend = f"Ollama ({omodel})"
        delay   = 0.0

    already_done = count_done(out) if args.resume else 0
    total = len(topics)
    done  = errors = 0
    s, e  = batch_range(args.batch)

    print(f"\nBackend : {backend}")
    print(f"Batch   : k{args.batch}  topics [{s}:{e}]  ({total} topics)")
    print(f"Output  : {out}")
    if args.resume:
        print(f"Resume  : skipping first {already_done} already-done topics")
    if args.limit:
        print(f"Limit   : {args.limit} new pairs this run")
    print()

    for i, topic in enumerate(topics, 1):
        if args.limit and done >= args.limit:
            print(f"\n  Limit of {args.limit} reached — run again with --resume to continue.")
            break
        if args.resume and i <= already_done:
            continue

        print(f"  [{i:2}/{total}] {topic[:65]}...")
        try:
            text = call(f"Topic: {topic}")
            data = parse_response(text)
            if data and "question" in data and "answer" in data:
                append_pair(out, to_record(data["question"], data["answer"]))
                done += 1
                print(f"         ✓  ({done} written)")
            else:
                print(f"         ✗  parse failed — raw response (first 300 chars):\n{text[:300]}")
                errors += 1
        except Exception as ex:
            print(f"         ✗  {ex}")
            errors += 1
        if delay:
            time.sleep(delay)

    print(f"\n✓ Batch k{args.batch}: {done} new  |  {already_done} skipped  |  {errors} errors  → {out}")


if __name__ == "__main__":
    main()