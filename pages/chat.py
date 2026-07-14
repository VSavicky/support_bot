import streamlit as st
import sys, os, json
from datetime import datetime
from ticketing import create_ticket

sys.stdout.reconfigure(encoding="utf-8")
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import build_graph
from chat_store import (
    create_session, rename_session, list_sessions, delete_session,
    start_generation, get_pending, clear_pending, get_message_meta,
)

SETTINGS_FILE = "settings.json"


def load_settings():
    default = {"k": 6, "confidence_threshold": 0.25, "temperature": 0.15,
               "show_timestamps": True, "show_confidence": True}
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        default.update(saved)
    return default


settings = load_settings()


@st.cache_resource
def get_graph():
    s = load_settings()
    return build_graph(s["k"], s["confidence_threshold"], s["temperature"])


app = get_graph()

if "active_thread_id" not in st.session_state:
    st.session_state.active_thread_id = None

st.markdown("""
<style>
div[data-testid="stSidebarUserContent"] button{text-align:left;justify-content:flex-start;border:none;background:transparent;padding:6px 10px;font-size:14px;}
div[data-testid="stSidebarUserContent"] button:hover{background:rgba(255,255,255,0.06);}
div[data-testid="stPopover"] button svg{display:none !important;}
div[data-testid="stPopover"] button{font-size:20px !important;padding:0 8px !important;min-height:30px !important;}
div[class*="st-key-bubble_user_"]{display:flex !important;justify-content:flex-end !important;width:100% !important;margin:6px 0;}
div[class*="st-key-bubble_user_"] [data-testid="stMarkdownContainer"]{background:#2563eb;color:white;padding:10px 14px;border-radius:14px 14px 2px 14px;width:fit-content !important;max-width:70% !important;margin-left:auto !important;word-wrap:break-word;overflow-wrap:break-word;}
div[class*="st-key-bubble_user_"] p{color:white;margin:0;}
div[class*="st-key-bubble_bot_"]{display:flex;justify-content:flex-start;width:100%;margin:6px 0;}
div[class*="st-key-bubble_bot_"] [data-testid="stMarkdownContainer"]{background:#262730;padding:10px 14px;border-radius:14px 14px 14px 2px;width:fit-content !important;max-width:70% !important;word-wrap:break-word;overflow-wrap:break-word;}
div[class*="st-key-typing_"]{display:flex;justify-content:flex-start;margin:6px 0;}
div[class*="st-key-typing_"] [data-testid="stMarkdownContainer"]{background:#262730;padding:12px 16px;border-radius:14px 14px 14px 2px;}
.typing-dot{width:6px;height:6px;border-radius:50%;background:#9ca3af;animation:blink 1.2s infinite ease-in-out both;display:inline-block;margin:0 2px;}
.typing-dot:nth-child(2){animation-delay:.2s;}
.typing-dot:nth-child(3){animation-delay:.4s;}
@keyframes blink{0%,80%,100%{opacity:.2;}40%{opacity:1;}}
</style>
""", unsafe_allow_html=True)

# боковое меню
with st.sidebar:
    if st.button("+ Новый диалог", use_container_width=True, type="primary"):
        thread_id = f"session_{os.urandom(4).hex()}"
        create_session(thread_id)
        st.session_state.active_thread_id = thread_id
        st.rerun()

    sessions = list_sessions()

    if sessions:
        st.caption("НЕДАВНИЕ")
        for s in sessions:
            is_active = s["thread_id"] == st.session_state.active_thread_id
            title = s["title"] or "Новый диалог"
            label = (("● " if is_active else "") + title)[:30]

            c1, c2 = st.columns([6, 1])
            with c1:
                if st.button(label, key=f"open_{s['thread_id']}", use_container_width=True):
                    st.session_state.active_thread_id = s["thread_id"]
                    st.rerun()
            with c2:
                with st.container(key=f"popover_{s['thread_id']}"):
                    with st.popover("⋮", use_container_width=False):
                        new_name = st.text_input("Название", value=title, key=f"rn_{s['thread_id']}")
                        cc1, cc2 = st.columns(2)
                        with cc1:
                            if st.button("Сохранить", key=f"save_{s['thread_id']}"):
                                rename_session(s["thread_id"], new_name)
                                st.rerun()
                        with cc2:
                            if st.button("Удалить", key=f"del_{s['thread_id']}"):
                                delete_session(s["thread_id"])
                                if is_active:
                                    st.session_state.active_thread_id = None
                                st.rerun()
    else:
        st.caption("Диалогов пока нет")

if not sessions:
    st.session_state.active_thread_id = None

if st.session_state.active_thread_id is None:
    st.markdown("""
        <div style="text-align:center; padding:100px 20px; opacity:.6">
            <h2>Чат поддержки IqDialer</h2>
            <p>Создайте новый диалог, чтобы начать</p>
        </div>
    """, unsafe_allow_html=True)
    st.stop()

# чат
thread_id = st.session_state.active_thread_id
config = {"configurable": {"thread_id": thread_id}}

state = app.get_state(config)
history = state.values.get("history", []) if state.values else []
meta = get_message_meta(thread_id)

for i, msg in enumerate(history):
    is_user = msg.type == "human"

    with st.container(key=f"bubble_{'user' if is_user else 'bot'}_{i}"):
        st.markdown(msg.content)

    if not is_user and i in meta:
        m = meta[i]
        footer_parts = []
        if settings.get("show_timestamps", True) and m.get("duration_seconds") is not None:
            footer_parts.append(f"{m['duration_seconds']}с")
        if settings.get("show_confidence", True) and m.get("confidence") is not None:
            footer_parts.append(f"confidence: {m['confidence']:.2f}")
        if footer_parts:
            st.caption("  ·  ".join(footer_parts))
        if m.get("needs_operator"):
            st.warning("Бот не уверен в ответе — предлагаю создать заявку для оператора")
            if st.button("Создать заявку", key=f"ticket_{thread_id}_{i}"):
                question_text = history[i - 1].content if i > 0 else "Вопрос не найден"
                ticket = create_ticket(
                    summary=question_text[:80],
                    description=f"Вопрос клиента: {question_text}\n\nОтвет бота: {msg.content}",
                    thread_id=thread_id,
                )
                st.success(f"Заявка создана: {ticket['id']}")

pending = get_pending(thread_id)
is_generating = pending is not None and pending["status"] == "generating"


@st.fragment(run_every=1)
def poll(tid):
    p = get_pending(tid)
    if p is None:
        return
    if p["status"] == "generating":
        with st.container(key="typing_indicator"):
            st.markdown('<span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>', unsafe_allow_html=True)
    else:
        clear_pending(tid)
        st.rerun()


if pending is not None:
    poll(thread_id)

question = st.chat_input("Напишите вопрос...", disabled=is_generating)
if question:
    is_first_message = len(history) == 0
    start_generation(thread_id, question, app, is_first_message)
    st.rerun()