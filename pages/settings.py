import streamlit as st
import json
import os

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

st.subheader("Значения по умолчанию для чата")
k = st.slider("Количество чанков (k)", 1, 10, settings["k"])
confidence_threshold = st.slider("Порог уверенности", 0.0, 1.0, settings["confidence_threshold"], 0.05)
temperature = st.slider("Temperature", 0.0, 1.0, settings["temperature"], 0.05)

st.divider()
st.subheader("Отображение в чате")
show_timestamps = st.checkbox("Показывать время генерации ответа", value=settings["show_timestamps"])
show_confidence = st.checkbox("Показывать confidence", value=settings["show_confidence"])

if st.button("Сохранить настройки", type="primary"):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "k": k, "confidence_threshold": confidence_threshold, "temperature": temperature,
            "show_timestamps": show_timestamps, "show_confidence": show_confidence,
        }, f)
    st.success("Сохранено! Новые значения подхватятся при следующем открытии чата.")

st.divider()
st.subheader("Правила бота (rules.txt)")

with open("rules.txt", encoding="utf-8") as f:
    rules_text = f.read()

edited_rules = st.text_area("Редактировать правила", rules_text, height=500)

if st.button("Сохранить правила", type="primary"):
    with open("rules.txt", "w", encoding="utf-8") as f:
        f.write(edited_rules)
    st.success("Правила сохранены!")