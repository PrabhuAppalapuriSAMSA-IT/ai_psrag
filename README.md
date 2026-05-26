# PSRAG Assistant — Odoo 18/19 AI Assistant

A specialized AI assistant for Odoo 18.0 and 19.0 — fine-tuned on your codebase and live database, running entirely on Apple M4 Pro (48 GB). Integrated as a floating chat widget in the Odoo backend and portal, with WhatsApp service group support.

**What it does:**
- Level 1 functional Odoo support — Sales, Purchase, Inventory, Accounting, CRM, HR, Helpdesk, Projects
- Live Odoo database access (CRUD) as the authenticated user — respects Odoo's own `ir.rule`
- Field-level access control via the `psrag.access.rule` Odoo model (whitelist per model)
- Portal users scoped to their own data; internal users get full access
- WhatsApp service group integration — context window, ticket creation, article creation
- True token streaming for knowledge answers; full agentic loop for tool calls
- Escalation to human support via Odoo Discuss

---

## Directory Structure

```
ai_psrag/
├── agents/
│   ├── base.py              # Shared LLM + ChromaDB logic
│   └── odoo_agent.py        # User-aware agent: portal / internal / WhatsApp modes
├── prompt/
│   ├── bakend_system_prompt.py     # Internal user system prompt
│   ├── portal_system_prompt.py     # Portal user system prompt
│   └── whatsapp_system_prompt.py   # WhatsApp service group system prompt
├── context/
│   └── ingest.py            # Index codebase into ChromaDB
├── training/
│   ├── extract_training_data.py      # Extract code from local addons
│   ├── extract_odoo_data.py          # Extract data from live Odoo via RPC
│   ├── extract_odoo_docs.py          # Clone and index official Odoo docs
│   ├── extract_session_pairs.py      # Extract real user chat history → training pairs
│   ├── claude_export_parser.py       # Parse Claude conversation exports
│   ├── generate_synthetic.py         # Generate Q&A pairs via Claude API
│   ├── generate_tool_batches.py      # Tool-use + anti-hallucination examples
│   ├── generate_persona_batches.py   # Portal + internal persona examples
│   ├── generate_knowledge_batches.py # Knowledge Q&A batches
│   ├── merge_data.py                 # Merge all sources into train/valid split
│   └── finetune.py                   # MLX LoRA training, fuse, register
├── scripts/
│   ├── setup.sh             # First-time environment setup
│   └── train_auto_resume.sh # Watchdog: auto-restarts training on OOM crash
├── access_guard.py          # Field-level whitelist enforcement (loaded from Odoo)
├── odoo_gateway.py          # Odoo JSON-RPC CRUD wrapper
├── escalation.py            # Live chat handoff to support team
├── whatsapp.py              # WhatsApp message parsing, context window, routing
├── api_server.py            # FastAPI REST server
├── config.py                # Central config (reads .env)
├── main.py                  # CLI entry point
└── .env                     # Your credentials (never commit this)
```

**Odoo modules** (in `psrag/`):
```
psrag/
├── samsa_psrag_assistant/   # Floating chat widget (backend + portal), access rules UI
└── samsa_psrag_whatsapp/    # WhatsApp webhook receiver and agent dispatch
```

---

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.11+ | |
| Ollama | latest | [ollama.com](https://ollama.com) |
| MLX / mlx-lm | latest | `pip install mlx-lm` (Apple Silicon only) |
| Apple Silicon | M1–M4 | 48 GB recommended for 27B+ models |

---

## Step 1 — Initial Setup

```bash
bash ai_psrag/scripts/setup.sh
```

Or manually:

```bash
pip install -r ai_psrag/requirements.txt
pip install mlx-lm
ollama pull nomic-embed-text
```

---

## Step 2 — Configure `.env`

```env
# Odoo instance
ODOO_URL=http://localhost:8069
ODOO_DB=your_database_name
ODOO_USER=admin
ODOO_PASSWORD=your_password

# Service account used by the portal proxy (internal user with sufficient rights)
# Same as ODOO_USER/PASSWORD above unless you have a dedicated service account

# Active model (update after training)
MODEL_CODE=psrag-assistant:q4km
MODEL_EMBED=nomic-embed-text
OLLAMA_BASE_URL=http://localhost:11434

# Paths
ODOO_BASE=/Users/admin/PycharmProjects/19.0
ODOO_BASE_18=/Users/admin/PycharmProjects/18.0
CHROMA_DB_PATH=/Users/admin/PycharmProjects/19.0/ai_psrag/data/chroma_db

# WhatsApp trigger keyword (default: @psragent)
WA_TRIGGER=@psragent
WA_CONTEXT_WINDOW=30

# Knowledge article search (requires extract_odoo_data.py to have run)
ARTICLES_SEARCH_ENABLED=false

# Claude API (only needed for synthetic data generation)
ANTHROPIC_API_KEY=sk-ant-...
```

---

## Step 3 — Field-Level Access Control

Access rules are configured directly in Odoo: **Settings → Technical → PSRAG AI → Field Visibility Rules**.

Each rule defines which fields the AI is allowed to read or write for a given model. If no rule exists for a model, all fields are accessible. If a rule exists, only the listed fields (plus `id`) are exposed — new fields are blocked by default (whitelist approach).

Demo data is included — install the `samsa_psrag_assistant` module and it pre-populates rules for the most common models (sale.order, res.partner, account.move, helpdesk.ticket, etc.).

To reload rules without restarting the server:

```bash
curl -X POST http://localhost:8000/api/access_rules/reload
```

---

## Step 4 — Build the Knowledge Base (ChromaDB)

```bash
# Index local Odoo codebase (c19.0, e19.0, psrag, design-themes, etc.)
python3 ai_psrag/context/ingest.py
```

Safe to run while the API server is live. The script writes to a staging directory (`chroma_db_staging/`) and does an atomic `os.rename()` swap at the end — the live collection is never touched until the new index is fully built. In-flight queries on the old index complete normally; the next query after the swap picks up the new data automatically. No server restart needed.

`--reset` is accepted for backwards compatibility but is a no-op — staging always starts clean.

Indexed paths are defined in `config.py → INGEST_PATHS`. Code RAG is automatically skipped for functional questions (no code keywords detected) to keep chatter responses fast.

---

## Step 5 — Training Workflow

### 5a. Extract training data

```bash
# Code from local addon directories
python3 ai_psrag/training/extract_training_data.py

# Knowledge articles and records from live Odoo
python3 ai_psrag/training/extract_odoo_data.py

# Official Odoo documentation (clones from GitHub)
python3 ai_psrag/training/extract_odoo_docs.py

# Real user chat history — portal, internal, WhatsApp (run this before every retrain)
python3 ai_psrag/training/extract_session_pairs.py

# Parse exported Claude conversations (optional)
python3 ai_psrag/training/claude_export_parser.py
```

`extract_session_pairs.py` reads from `data/sessions/` (current + up to 5 archived sessions per user). It:
- Filters out error responses, escalation messages, and WhatsApp context dumps
- Keeps each exchange with up to 2 prior turns as context (multi-turn patterns)
- Detects language and prints a distribution report — if one language exceeds 80%, it warns you to add synthetic examples for the underrepresented languages before retraining
- Outputs `data/chat_sessions.jsonl`, which is automatically picked up by `merge_data.py`

```bash
# Dry run — see how many pairs exist and their language breakdown, without writing anything
python3 ai_psrag/training/extract_session_pairs.py --dry-run
```

### 5b. Generate tool-use and persona batches

```bash
# Multi-turn CREATE flows + anti-hallucination correction examples
python3 ai_psrag/training/generate_tool_batches.py

# Portal user + internal L1 support personas (with system context baked in)
python3 ai_psrag/training/generate_persona_batches.py

# Synthetic knowledge Q&A (requires Anthropic API key)
python3 ai_psrag/training/generate_synthetic.py --all
```

**What each generator produces:**

| File | Content |
|---|---|
| `batch_t1/t2.jsonl` | Tool-use: single-turn search/read + multi-turn CREATE flows + anti-hallucination corrections |
| `tool_use_portal.jsonl` | Portal persona: own orders/invoices/tickets, products, KB articles, access restriction enforcement |
| `tool_use_internal.jsonl` | Internal L1 persona: full Odoo access, all modules, German language examples |
| `batch_k*.jsonl` | Knowledge Q&A pairs |

### 5c. Merge all sources

Run all extraction and generation steps in order, then merge:

```bash
# 1. Static sources (run once, or when code/docs change)
python3 ai_psrag/training/extract_training_data.py       # addon code
python3 ai_psrag/training/extract_odoo_data.py           # live Odoo records
python3 ai_psrag/training/extract_odoo_docs.py           # official Odoo docs

# 2. Synthetic + tool-use examples (re-run when prompts or tool schemas change)
python3 ai_psrag/training/generate_tool_batches.py       # tool-use + anti-hallucination
python3 ai_psrag/training/generate_persona_batches.py    # portal + internal personas
python3 ai_psrag/training/generate_knowledge_batches.py  # knowledge Q&A
python3 ai_psrag/training/generate_synthetic.py --all    # Claude-generated Q&A (needs API key)

# 3. Real chat history (run before every retrain — picks up new user conversations)
python3 ai_psrag/training/extract_session_pairs.py

# 4. Merge everything → train_final.jsonl + valid_final.jsonl
python3 ai_psrag/training/merge_data.py
```

`merge_data.py` auto-discovers `synthetic_*.jsonl`, `tool_use_*.jsonl`, `batch_k*.jsonl`, `batch_t*.jsonl`, and `chat_sessions.jsonl`. It deduplicates by MD5 hash and splits 90/10 into train/valid.

Output: `training/data/train_final.jsonl` + `training/data/valid_final.jsonl`

### 5d. Fine-tune

| Profile | Base Model | RAM | Notes |
|---|---|---|---|
| `fast` | Qwen2.5-Coder-7B-4bit | ~4.5 GB | Testing only |
| `balanced` | Qwen2.5-14B-Instruct-4bit | ~9 GB | Good quality/speed |
| `complex` | Qwen2.5-32B-Instruct-4bit | ~18 GB | Deep reasoning |
| `qwen3-8b` | Qwen3-8B-4bit | ~5 GB | Remote 16 GB server |
| **`qwen3.6-27b`** | **Qwen3.6-27B-4bit** | **~16 GB** | **Recommended** |

```bash
python3 ai_psrag/training/finetune.py --profile qwen3.6-27b

# Or use the watchdog (auto-restarts on OOM, recommended for long runs)
bash ai_psrag/scripts/train_auto_resume.sh qwen3.6-27b
```

Training is chunked into 100-step segments with automatic resume. Existing adapters are archived before each new run:
```
adapters/archive/psrag-qwen3.6-27b-4bit-iter1500-20260521-1423/
```

### 5e. Fuse adapters into a standalone model

```bash
python3 ai_psrag/training/finetune.py --profile qwen3.6-27b --fuse

# Custom name
python3 ai_psrag/training/finetune.py --profile qwen3.6-27b --fuse --name psrag-v3-27b
```

### 5f. Register with Ollama

```bash
# Auto-detects most recently fused model
python3 ai_psrag/training/finetune.py --register --tag psrag-assistant:q4km
```

The Modelfile bakes in `/no_think` (disables Qwen3 chain-of-thought) and the anti-hallucination system prompt (no code blocks, no fake creation claims, tool-tag-only database access).

Update `config.py`:
```python
MODEL_CODE = "psrag-assistant:q4km"
```

### 5g. Test

```bash
ollama run psrag-assistant:q4km
```

---

## Step 6 — Run the API Server

```bash
uvicorn ai_psrag.api_server:app --host 0.0.0.0 --port 8000 --reload
```

Docs: `http://localhost:8000/docs`

---

## Step 7 — Install Odoo Modules

1. Add `psrag` to your `addons_path` in the Odoo config file
2. In Odoo: **Apps → Update Apps List → Install `PSRAG AI Assistant`**
3. In **Settings → PSRAG AI**:
   - Set the **API URL** (e.g. `http://localhost:8000`)
   - Set the **Support Group** — members of this group are added to escalated Discuss channels (default: Helpdesk / Manager)
4. Hard-refresh the browser (`Cmd+Shift+R`) — the chat icon appears in the systray

The chat widget works in both the **backend** (internal users) and the **portal** (customer-facing).

---

## API Reference

### Portal / internal chat (used by Odoo module)

```bash
# Streaming SSE — used by the Odoo chat widget
curl -N -X POST http://localhost:8000/api/portal/stream \
  -H "Content-Type: application/json" \
  -d '{"question": "Create a helpdesk ticket for me", "user_login": "admin", "is_portal": false}'

# Conversation history
curl "http://localhost:8000/api/portal/history?user_login=admin"

# Start a new session (archives current)
curl -X POST http://localhost:8000/api/portal/new_session \
  -d '{"user_login": "admin"}'
```

### Odoo-authenticated chat (token-based)

```bash
# Log in
curl -X POST http://localhost:8000/api/auth \
  -d '{"login": "admin", "password": "admin"}'
# → {"token": "...", "user_login": "admin", "groups": [...]}

# Chat
curl -X POST http://localhost:8000/api/odoo/chat \
  -d '{"token": "...", "question": "Show confirmed orders this month"}'

# Streaming
curl -N -X POST http://localhost:8000/api/odoo/stream \
  -d '{"token": "...", "question": "List open vendor bills"}'

# Log out
curl -X POST http://localhost:8000/api/auth/logout -d '{"token": "..."}'
```

### WhatsApp

```bash
# Record a message into the group context buffer
curl -X POST http://localhost:8000/api/whatsapp/record \
  -d '{"group_id": "49123@g.us", "from_name": "Max", "phone": "+49123", "body": "SO-1042 liefert nicht"}'

# Process an @mention (returns JSON reply)
curl -X POST http://localhost:8000/api/whatsapp/process \
  -d '{"group_id": "49123@g.us", "from_name": "Max", "phone": "+49123", "body": "@psragent erstelle ein Ticket"}'
```

### Access rules

```bash
# Reload rules from Odoo (after editing in UI) — clears agent cache
curl -X POST http://localhost:8000/api/access_rules/reload
```

---

## Access Control

Two layers always apply:

```
User question
  → AccessGuard (psrag.access.rule whitelist)
      No rule for model? → all fields pass through
      Rule exists? → only allowed_fields (+ id) pass
  → Odoo RPC (as the authenticated user)
      Odoo denies? → RPCError returned as message
      Odoo allows? → records returned, field-filtered
  → LLM → answer
```

Portal users are additionally scoped by `ir.rule` — the agent runs as `sudo(portal_uid)` so Odoo automatically enforces record-level access.

---

## Streaming Architecture

```
Browser → Odoo controller (/psrag/stream)
        → FastAPI /api/portal/stream
        → OdooAgent.stream()
              ├─ Probe first 40 chars
              │    No tool tag? → stream tokens live (user sees text immediately)
              └─ Tool tag detected? → agentic loop → single yield when done
```

For functional knowledge questions (~50% of chatter), the user sees the first word within ~1 second. For tool calls (search, create, etc.), the response appears after all database operations complete.

---

## Model Management

```bash
# List fused models
ls ai_psrag/training/models/

# List archived adapter sets
ls ai_psrag/training/adapters/archive/

# Switch active model
# Edit config.py: MODEL_CODE = "psrag-assistant:q4km"

# Ollama
ollama list
ollama rm psrag-assistant:old-version
```

---

## Troubleshooting

**`(no response)` in Odoo chatter**
The AccessGuard failed to load rules (module not installed yet). It falls back to unrestricted mode and continues. Install the `samsa_psrag_assistant` module and restart the FastAPI server.

**Read timeout in portal**
The LLM is taking longer than the controller timeout. The stream endpoint sends keep-alive SSE comments every 25 seconds during tool execution — ensure the Odoo controller timeout matches (`timeout=(10, 300)` in `chat.py`).

**Agent returns fake data / JSON blocks**
The hallucination correction loop fires up to 3 times. If it still fails, restart the FastAPI server (reloads the system prompt with the latest anti-hallucination rules) and try again.

**`Object psrag.access.rule doesn't exist`**
The Odoo module is not installed. Install `samsa_psrag_assistant` via Apps. Until then, the agent runs unrestricted.

**Qwen3 `<think>` tokens appearing in responses**
The Modelfile includes `/no_think` in the system layer. If tokens still appear, `OdooAgent._strip_think()` strips them at runtime before any processing.

**ChromaDB empty / no RAG context**
```bash
python3 ai_psrag/context/ingest.py --reset
```

**Training resumes from wrong adapters**
Check `ai_psrag/training/adapters/training_state.json` — it records which base model the adapters belong to. Archived adapter sets are in `adapters/archive/`.

**`ModuleNotFoundError: No module named 'mlx_lm'`**
```bash
pip install mlx-lm
```
MLX is Apple Silicon only. On non-Apple hardware, use a different fine-tuning framework (e.g. Unsloth + HuggingFace Transformers).