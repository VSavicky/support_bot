import streamlit as st
from datetime import datetime
from kb_utils import list_documents
from chat_store import list_sessions

st.set_page_config(page_title="IqDialer Bot", layout="wide")

chat_page = st.Page("pages/chat.py", title="Чат")
kb_page = st.Page("pages/knowledge_base.py", title="База знаний")
tickets_page = st.Page("pages/tickets.py", title="Заявки")
settings_page = st.Page("pages/settings.py", title="Настройки")

def relative_time(iso_str):
    try:
        dt = datetime.fromisoformat(iso_str)
    except Exception:
        return ""
    delta = datetime.now() - dt
    if delta.days == 0:
        if delta.seconds < 60:
            return "только что"
        if delta.seconds < 3600:
            return f"{delta.seconds // 60} мин назад"
        return f"{delta.seconds // 3600} ч назад"
    if delta.days == 1:
        return "вчера"
    if delta.days < 7:
        return f"{delta.days} дн назад"
    return dt.strftime("%d.%m.%Y")


st.markdown("""
<style>
    div[class*="st-key-home_card_"] button {
        height: 90px;
        text-align: left;
        justify-content: flex-start;
        white-space: normal;
        border-radius: 10px;
    }
</style>
""", unsafe_allow_html=True)


def clickable_card(key, icon_letter, color, title, subtitle, target_page):
    with st.container(key=key):
        label = f"**{title}**  ·  {subtitle}"
        if st.button(label, key=f"btn_{key}", use_container_width=True):
            st.switch_page(target_page)


def home():
    st.markdown("## Добро пожаловать в IqDialer Bot")
    st.write("")

    docs = list_documents()
    total_docs = len(docs)

    st.markdown("### Датасет")
    col1, col2 = st.columns(2)
    with col1:
        clickable_card("home_card_kb", "Б", "#22c55e", "support_docs", f"{total_docs} файлов", kb_page)
    with col2:
        clickable_card("home_card_kb_all", "→", "#374151", "Показать все", "База знаний", kb_page)

    st.write("")
    st.markdown("### Чат")
    sessions = list_sessions()[:2]
    cols = st.columns(3)
    for i, s in enumerate(sessions):
        with cols[i]:
            title = s["title"] or "Новый диалог"
            clickable_card(f"home_card_chat_{i}", title[0].upper(), "#f97316", title, relative_time(s["updated_at"]), chat_page)
    with cols[len(sessions)]:
        clickable_card("home_card_chat_all", "→", "#374151", "Показать все", "Чат", chat_page)


home_page = st.Page(home, title="Главная", default=True)
pg = st.navigation([home_page, chat_page, kb_page, tickets_page, settings_page])
pg.run()