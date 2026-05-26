"""
PSRAG Assistant — Modern ChatGPT-Style UI (Gradio 6 compatible)
==============================================================
"""

import json
import uuid
import datetime
from pathlib import Path
import gradio as gr
import httpx

API_URL    = "http://localhost:8000"
OLLAMA_URL = "http://localhost:11434"
TIMEOUT    = 120
HISTORY_FILE = Path(__file__).parent / "data" / "chat_history.json"
HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)

# ------------------------------------------------------------------
# Storage Helpers
# ------------------------------------------------------------------

def load_history():
    if not HISTORY_FILE.exists():
        return {}
    try:
        return json.loads(HISTORY_FILE.read_text())
    except:
        return {}

def save_history(history_data):
    try:
        print(f"DEBUG: Saving history to {HISTORY_FILE.absolute()}")
        HISTORY_FILE.write_text(json.dumps(history_data, indent=2))
        print(f"DEBUG: Save successful. Current count: {len(history_data)}")
    except Exception as e:
        print(f"DEBUG: Save failed: {e}")

def get_history_list(query=""):
    hist = load_history()
    sorted_items = sorted(
        hist.items(),
        key=lambda x: x[1].get("updated_at", ""),
        reverse=True
    )
    if query:
        q = query.lower()
        sorted_items = [(k, v) for k, v in sorted_items if q in v.get("title", "").lower()]
        return [(v.get("title", "New Chat"), k) for k, v in sorted_items]
    return [(v.get("title", "New Chat"), k) for k, v in sorted_items[:5]]

# ------------------------------------------------------------------
# Startup detection
# ------------------------------------------------------------------

def _server_alive(url: str) -> bool:
    try:
        httpx.get(url, timeout=2)
        return True
    except Exception:
        return False

def _ollama_models() -> list:
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=5)
        if r.status_code == 200:
            return [m["name"] for m in r.json().get("models", [])]
    except Exception:
        pass
    return []

# ------------------------------------------------------------------
# API Helpers
# ------------------------------------------------------------------

def _sse_chunks(url: str, payload: dict):
    with httpx.stream("POST", url, json=payload, timeout=TIMEOUT) as r:
        for line in r.iter_lines():
            line = line.strip()
            if not line.startswith("data: "):
                continue
            chunk = line[6:]
            if chunk == "[DONE]":
                return
            if chunk.startswith("[ERROR]"):
                yield f"\n\n{chunk[7:].strip()}"
                return
            yield chunk

def _ollama_stream(model: str, messages: list):
    prompt_parts = []
    for m in messages:
        role    = m.get("role", "user")
        content = m.get("content", "")
        if role == "user":
            prompt_parts.append(f"<|im_start|>user\n{content}<|im_end|>")
        elif role == "assistant":
            prompt_parts.append(f"<|im_start|>assistant\n{content}<|im_end|>")
    prompt_parts.append("<|im_start|>assistant\n")
    prompt = "\n".join(prompt_parts)

    def _iter_ndjson(r):
        buf = ""
        for raw in r.iter_text():
            buf += raw
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                line = line.strip()
                if not line: continue
                try: yield json.loads(line)
                except: continue

    got_any = False
    try:
        with httpx.stream("POST", f"{OLLAMA_URL}/api/chat",
            json={"model": model, "messages": messages, "stream": True}, timeout=TIMEOUT) as r:
            for data in _iter_ndjson(r):
                content = data.get("message", {}).get("content", "")
                if content:
                    got_any = True
                    yield content
                if data.get("done"): break
    except: pass

    if not got_any:
        with httpx.stream("POST", f"{OLLAMA_URL}/api/generate",
            json={"model": model, "prompt": prompt, "stream": True}, timeout=TIMEOUT) as r:
            for data in _iter_ndjson(r):
                content = data.get("response", "")
                if content: yield content
                if data.get("done"): return

def api_login(login: str, password: str):
    try:
        r = httpx.post(f"{API_URL}/api/auth", json={"login": login, "password": password}, timeout=15)
        if r.status_code == 200: return True, r.json()
        return False, r.json().get("detail", r.text)
    except Exception as e: return False, f"Cannot reach server: {e}"

def api_logout(token: str):
    try: httpx.post(f"{API_URL}/api/auth/logout", json={"token": token}, timeout=5)
    except: pass

# ------------------------------------------------------------------
# UI Components & Styling
# ------------------------------------------------------------------

CSS = """
/* ── Main Layout ────────────────────────────────────────── */
.main-container {
    max-width: 900px !important;
    margin: 0 auto !important;
    background: transparent !important;
}

#header-row {
    align-items: center !important;
    padding: 10px 0 !important;
    margin-bottom: 20px !important;
    border-bottom: 1px solid #f0f0f0 !important;
}

#title-area h1 {
    font-size: 1.5rem !important;
    margin: 0 !important;
    font-weight: 700 !important;
}

.status-dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    margin-right: 6px;
}

/* ── Chatbot Styling ────────────────────────────────────── */
#main-chatbot {
    border: none !important;
    background: transparent !important;
    flex-grow: 1 !important;
}
#main-chatbot .message {
    padding: 12px 0 !important;
}

/* ── Input Box ──────────────────────────────────────────── */
.input-row {
    border: 1.5px solid #e0e0e0 !important;
    border-radius: 16px !important;
    background: #ffffff !important;
    padding: 8px 8px 8px 16px !important;
    box-shadow: 0 2px 8px rgba(0,0,0,0.06) !important;
    transition: border-color 0.2s ease, box-shadow 0.2s ease !important;
    margin-top: 12px !important;
    align-items: flex-end !important;
    gap: 8px !important;
    flex-wrap: nowrap !important;
}
.input-row:focus-within {
    border-color: #3b82f6 !important;
    box-shadow: 0 2px 14px rgba(59,130,246,0.14) !important;
}

#msg-input textarea {
    border: none !important;
    box-shadow: none !important;
    font-size: 15px !important;
    background: transparent !important;
    resize: none !important;
    color: #1a1a1a !important;
    line-height: 1.5 !important;
    padding: 4px 0 !important;
}

.send-col {
    min-width: 40px !important;
    max-width: 40px !important;
    flex-shrink: 0 !important;
    display: flex !important;
    flex-direction: column !important;
    gap: 4px !important;
    padding-bottom: 2px !important;
}

#btn-send, #btn-stop {
    min-width: 36px !important;
    max-width: 36px !important;
    height: 36px !important;
    border-radius: 50% !important;
    padding: 0 !important;
    font-size: 15px !important;
    font-weight: bold !important;
    border: none !important;
    transition: transform 0.1s ease, background 0.2s ease !important;
    cursor: pointer !important;
}

/* Custom colors for buttons */
#btn-send {
    background: #000000 !important;
    color: #ffffff !important;
}
#btn-send:hover {
    background: #2a2a2a !important;
}

#btn-stop {
    background: #f3f4f6 !important;
    color: #374151 !important;
}
#btn-stop:hover {
    background: #e5e7eb !important;
}

/* ── Sidebar Styling ────────────────────────────────────── */
#sidebar-content {
    background: #f9fafb !important;
    border-right: 1px solid #e5e7eb !important;
    height: 100vh !important;
}

.history-item {
    padding: 8px 12px !important;
    margin: 4px 0 !important;
    border-radius: 8px !important;
    cursor: pointer !important;
    font-size: 0.9rem !important;
    white-space: nowrap !important;
    overflow: hidden !important;
    text-overflow: ellipsis !important;
    transition: background 0.2s !important;
}
.history-item:hover {
    background: #e5e7eb !important;
}

/* ── Sidebar History Radio ──────────────────────────────── */
#hist-search textarea, #hist-search input {
    border-radius: 8px !important;
    font-size: 0.85rem !important;
}

#hist-radio .wrap {
    gap: 2px !important;
}

#hist-radio label {
    display: flex !important;
    align-items: center !important;
    padding: 8px 12px !important;
    border-radius: 8px !important;
    cursor: pointer !important;
    font-size: 0.88rem !important;
    white-space: nowrap !important;
    overflow: hidden !important;
    text-overflow: ellipsis !important;
    transition: background 0.15s !important;
    border: none !important;
    background: transparent !important;
    width: 100% !important;
}

#hist-radio label:hover {
    background: #e5e7eb !important;
}

#hist-radio label.selected {
    background: #dbeafe !important;
    font-weight: 600 !important;
}

#hist-radio input[type="radio"] {
    display: none !important;
}

/* Hide footer */
footer { display: none !important; }
"""

api_up = _server_alive(f"{API_URL}/")
models = _ollama_models() or ["psrg-assistant"]
mode_label = "Full Stack" if api_up else "Direct Mode"
mode_color = "#10b981" if api_up else "#f59e0b"

with gr.Blocks(title="PSRAG Assistant") as demo:
    # State
    session = gr.State({"token": None, "user_login": None, "groups": []})
    current_chat_id = gr.State(None)
    
    with gr.Sidebar(elem_id="sidebar-content"):
        gr.Markdown("### PSRAG Assistant")
        btn_new_chat = gr.Button("+ New Chat", variant="primary", size="sm")
        
        gr.Markdown("#### Recent Chats")
        search_box = gr.Textbox(
            placeholder="🔍 Search chats...",
            label=None,
            show_label=False,
            container=False,
            elem_id="hist-search",
        )
        history_list = gr.Radio(
            choices=get_history_list(),
            label=None,
            show_label=False,
            container=False,
            elem_id="hist-radio",
        )
        
        gr.HTML("<div style='flex:1'></div>")
        gr.Markdown("---")
        # Auth (Sidebar bottom)
        with gr.Accordion("Odoo Login", open=False, visible=api_up) as login_acc:
            inp_login    = gr.Textbox(label="Login", placeholder="admin", container=False)
            inp_password = gr.Textbox(label="Password", type="password", container=False)
            btn_login    = gr.Button("Log in", variant="primary", size="sm")
            login_info   = gr.Markdown("")
        btn_logout = gr.Button("Log out", size="sm", variant="stop", visible=False)

    with gr.Column(elem_classes="main-container"):
        # ── Header ────────────────────────────────────────────────
        with gr.Row(elem_id="header-row"):
            with gr.Column(elem_id="title-area", scale=3):
                gr.Markdown(f"# PSRAG Assistant")
                gr.HTML(f"<div style='font-size: 0.85rem; color: #666;'><span class='status-dot' style='background:{mode_color}'></span>{mode_label}</div>")
            
            with gr.Column(scale=2):
                model_dd = gr.Dropdown(
                    choices=models, 
                    value=models[0] if models else None,
                    label=None,
                    container=False,
                    interactive=True
                )

        # ── Chat Area ─────────────────────────────────────────────
        chatbot = gr.Chatbot(
            elem_id="main-chatbot",
            show_label=False,
            height=600
        )

        # ── Input Area ────────────────────────────────────────────
        with gr.Row(elem_classes="input-row"):
            msg_box = gr.Textbox(
                placeholder="Message PSRAG Assistant...",
                lines=2,
                max_lines=10,
                label=None,
                container=False,
                autofocus=True,
                scale=10,
                elem_id="msg-input",
            )
            with gr.Column(scale=0, min_width=44, elem_classes="send-col"):
                btn_send = gr.Button("↑", variant="primary", elem_id="btn-send", size="sm")
                btn_stop = gr.Button("■", variant="secondary", elem_id="btn-stop", size="sm")

        with gr.Row(variant="ghost"):
            btn_escalate = gr.Button("🙋 Help", size="sm", visible=api_up)
        
        escalate_out = gr.Markdown("")

    # ── Logic ─────────────────────────────────────────────────────

    def on_login(lv, pv, sess):
        ok, data = api_login(lv, pv)
        if ok:
            new_sess = {"token": data["token"], "user_login": data["user_login"], "groups": data["groups"]}
            return (
                new_sess, 
                gr.update(value=f"✓ Logged in as **{data['user_login']}**", color="green"),
                gr.update(visible=True),
                gr.update(open=False)
            )
        return sess, gr.update(value=f"❌ {data}"), gr.update(visible=False), gr.update(open=True)

    btn_login.click(on_login, [inp_login, inp_password, session], [session, login_info, btn_logout, login_acc])

    def on_logout(sess):
        api_logout(sess.get("token"))
        return {"token": None, "user_login": None, "groups": []}, gr.update(visible=False), [], gr.update(value="")

    btn_logout.click(on_logout, [session], [session, btn_logout, chatbot, login_info])

    def _save_chat(chat_id, title, hist):
        all_hist = load_history()
        if chat_id not in all_hist:
            all_hist[chat_id] = {
                "title": title or "Chat",
                "created_at": datetime.datetime.now().isoformat(),
            }
        all_hist[chat_id]["messages"] = hist
        all_hist[chat_id]["updated_at"] = datetime.datetime.now().isoformat()
        save_history(all_hist)

    def chat_stream(msg, hist, sess, model, chat_id):
        if not msg.strip():
            return hist, "", chat_id, gr.update()

        hist = list(hist or [])
        hist.append({"role": "user", "content": msg})
        hist.append({"role": "assistant", "content": "..."})

        # Assign chat_id BEFORE first yield so Stop never loses the entry
        is_new = chat_id is None
        if is_new:
            chat_id = str(uuid.uuid4())
            title = msg[:40] + "..." if len(msg) > 40 else msg
        else:
            title = None

        # Persist immediately — even if the stream is cancelled the entry survives
        _save_chat(chat_id, title, hist)
        yield hist, "", chat_id, gr.update(choices=get_history_list(), value=chat_id)

        token = sess.get("token")
        partial = ""

        try:
            if api_up:
                url = f"{API_URL}/api/odoo/stream" if token else f"{API_URL}/api/stream"
                payload = {"token": token, "question": msg} if token else {"question": msg}
                for chunk in _sse_chunks(url, payload):
                    partial += chunk
                    hist[-1] = {"role": "assistant", "content": partial}
                    yield hist, "", chat_id, gr.update()
            else:
                for chunk in _ollama_stream(model, hist[:-1]):
                    partial += chunk
                    hist[-1] = {"role": "assistant", "content": partial}
                    yield hist, "", chat_id, gr.update()

            # Final save with complete response
            _save_chat(chat_id, title, hist)
            yield hist, "", chat_id, gr.update(choices=get_history_list(), value=chat_id)

        except Exception as e:
            hist[-1] = {"role": "assistant", "content": f"⚠️ Error: {str(e)}"}
            _save_chat(chat_id, title, hist)
            yield hist, "", chat_id, gr.update(choices=get_history_list(), value=chat_id)

    send_ev = btn_send.click(chat_stream, [msg_box, chatbot, session, model_dd, current_chat_id], [chatbot, msg_box, current_chat_id, history_list])
    submit_ev = msg_box.submit(chat_stream, [msg_box, chatbot, session, model_dd, current_chat_id], [chatbot, msg_box, current_chat_id, history_list])
    
    btn_stop.click(None, None, None, cancels=[send_ev, submit_ev])
    
    def reset_chat():
        return [], "", None, gr.update(choices=get_history_list(), value=None)
    
    btn_new_chat.click(reset_chat, None, [chatbot, msg_box, current_chat_id, history_list])

    def load_chat(chat_id):
        if not chat_id: return [], None
        all_hist = load_history()
        chat_data = all_hist.get(chat_id, {})
        return chat_data.get("messages", []), chat_id

    history_list.change(load_chat, [history_list], [chatbot, current_chat_id])

    def on_search(query):
        return gr.update(choices=get_history_list(query), value=None)

    search_box.change(on_search, [search_box], [history_list])

    def on_escalate(sess):
        if not sess.get("token"): return "⚠️ Please log in to Odoo first."
        try:
            r = httpx.post(f"{API_URL}/api/odoo/escalate", json={"token": sess["token"], "topic": "User help"}, timeout=15)
            if r.status_code == 200:
                d = r.json()
                return f"✅ Escalated to **{d.get('channel_name')}**"
            return f"❌ Failed: {r.text}"
        except Exception as e: return f"❌ Error: {e}"

    btn_escalate.click(on_escalate, [session], [escalate_out])

    # ── Initialization ────────────────────────────────────────────
    def on_load():
        return gr.update(choices=get_history_list())

    demo.load(on_load, None, [history_list])

if __name__ == "__main__":
    demo.launch(
        server_name="0.0.0.0", 
        server_port=7860, 
        theme=gr.themes.Soft(),
        css=CSS
    )
