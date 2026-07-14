import streamlit as st
import sys, os
from datetime import datetime

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ticketing import list_tickets, update_status

st.markdown("## Заявки")
st.caption("Заявки, созданные ботом по вопросам, на которые не нашлось уверенного ответа")

tickets = list_tickets()

if not tickets:
    st.info("Заявок пока нет.")
else:
    STATUS_LABELS = {"new": "Новая", "in_progress": "В работе", "done": "Закрыта"}
    STATUS_COLORS = {"new": "#f97316", "in_progress": "#3b82f6", "done": "#22c55e"}

    for t in tickets:
        with st.container(border=True):
            col1, col2 = st.columns([5, 1])
            with col1:
                st.markdown(f"**{t['summary']}**")
                st.caption(t["description"])
                if t.get("client_contact"):
                    st.caption(f"Контакт: {t['client_contact']}")
                st.caption(f"Создана: {t['created_at'][:16].replace('T', ' ')}  ·  ID: {t['id']}")
            with col2:
                color = STATUS_COLORS.get(t["status"], "#6b7280")
                st.markdown(
                    f"<div style='background:{color}; color:white; padding:4px 10px; "
                    f"border-radius:6px; text-align:center; font-size:12px;'>{STATUS_LABELS.get(t['status'], t['status'])}</div>",
                    unsafe_allow_html=True,
                )
                new_status = st.selectbox(
                    "Статус", list(STATUS_LABELS.keys()), format_func=lambda x: STATUS_LABELS[x],
                    index=list(STATUS_LABELS.keys()).index(t["status"]), key=f"status_{t['id']}",
                    label_visibility="collapsed",
                )
                if new_status != t["status"]:
                    update_status(t["id"], new_status)
                    st.rerun()