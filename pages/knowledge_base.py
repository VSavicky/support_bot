import streamlit as st
import sys, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kb_utils import add_document, delete_document, list_documents, filename_to_url, categorize

CATEGORY_COLORS = {
    "FAQ": "#3b82f6",
    "Изменения в релизах": "#a855f7",
    "Интеграция": "#f97316",
    "Панель оператора": "#22c55e",
    "Панель супервайзера": "#ef4444",
    "Общее": "#6b7280",
}

st.markdown("## База знаний")


@st.dialog("Загрузить документы")
def upload_dialog():
    uploaded_files = st.file_uploader("Выберите файлы (.md, .txt)", type=["md", "txt"], accept_multiple_files=True)
    if st.button("Загрузить", type="primary", disabled=not uploaded_files):
        for uf in uploaded_files:
            text = uf.read().decode("utf-8")
            count = add_document(text, uf.name)
            st.success(f"{uf.name}: загружено {count} чанков")
        st.rerun()


if st.button("+ Добавить документ", type="primary"):
    upload_dialog()

st.divider()

docs = list_documents()

if not docs:
    st.info("База знаний пуста. Нажмите «+ Добавить документ» выше.")
else:
    groups = {}
    for filename, count in docs.items():
        cat = categorize(filename)
        groups.setdefault(cat, []).append((filename, count))

    for category in sorted(groups.keys()):
        items = sorted(groups[category])
        color = CATEGORY_COLORS.get(category, "#6b7280")
        st.markdown(f"#### {category}  ·  {len(items)}")

        cols = st.columns(3)
        for i, (filename, count) in enumerate(items):
            with cols[i % 3]:
                display_name = filename.replace(".md", "").split("__")[-1]
                with st.container(border=True):
                    st.markdown(f"""
                    <div style="display:flex; gap:10px; align-items:center;">
                        <div style="width:30px; height:30px; border-radius:7px; background:{color};
                                    display:flex; align-items:center; justify-content:center;
                                    font-weight:700; color:white; flex-shrink:0;">
                            {display_name[0].upper()}
                        </div>
                        <div>
                            <div style="font-weight:600; font-size:14px;">{display_name}</div>
                            <div style="font-size:12px; opacity:.6;">{count} чанков</div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                    st.write("")
                    c1, c2 = st.columns(2)
                    with c1:
                        url = filename_to_url(filename)
                    if url:
                        st.link_button("Источник", url, use_container_width=True)
                    else:
                        st.caption("Внутренний документ")
                    with c2:
                        if st.button("Удалить", key=f"del_{filename}", use_container_width=True):
                            delete_document(filename)
                            st.rerun()
        st.write("")