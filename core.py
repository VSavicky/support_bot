from typing import TypedDict, Annotated
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages
from langgraph.checkpoint.sqlite import SqliteSaver
import sqlite3
from langchain_ollama import ChatOllama
import re
from kb_utils import get_store, filename_to_url, get_latest_changelog_source, get_document_chunks


def build_graph(k=6, confidence_threshold=0.25, temperature=0.15):
    llm = ChatOllama(model="qwen2.5:14b", temperature=temperature)

    with open("rules.txt", encoding="utf-8") as f:
        system_prompt = f.read()

    class State(TypedDict):
        question: str
        context: list[str]
        sources: list[str]
        answer: str
        confidence: float
        history: Annotated[list, add_messages]
        valid: bool
        intent: str
        needs_operator: bool

    def validate_input(state):
        q = state["question"].strip()
        if len(q) < 3:
            return {**state, "valid": False,
                    "answer": "Пожалуйста, опишите ваш вопрос чуть подробнее — так я смогу лучше помочь.",
                    "needs_operator": False}
        letters = sum(c.isalpha() for c in q)
        if letters < 2:
            return {**state, "valid": False,
                    "answer": "Не совсем понял вопрос. Опишите, пожалуйста, словами, с чем нужна помощь.",
                    "needs_operator": False}
        return {**state, "valid": True}

    def route_after_validate(state):
        return "classify_topic" if state["valid"] else "end_invalid"

    def end_invalid(state):
        return state

    def classify_topic(state):
        history_text = ""
        for msg in state.get("history", [])[-4:]:
            role = "Клиент" if msg.type == "human" else "Оператор"
            history_text += f"{role}: {msg.content}\n"

        prompt = f"""Определи тип сообщения клиента службы поддержки IqDialer. Ответь строго одним словом:

ВОПРОС — если клиент задаёт конкретный вопрос про продукт IqDialer, которому нужен поиск по документации (настройки, функции, API, кампании, звонки и т.п.)
БЕСЕДА — если это приветствие, благодарность, прощание, короткая реплика без потребности в поиске информации
НЕ_ПО_ТЕМЕ — если вопрос вообще не связан с IqDialer (анекдоты, стихи, посторонние темы)

История разговора:
{history_text if history_text else "(начало разговора)"}

Сообщение клиента: "{state['question']}"

Ответь одним словом: ВОПРОС, БЕСЕДА или НЕ_ПО_ТЕМЕ."""
        result = llm.invoke(prompt).content.strip().upper()
        if "НЕ_ПО_ТЕМЕ" in result or "НЕ ПО ТЕМЕ" in result:
            intent = "off_topic"
        elif "БЕСЕД" in result:
            intent = "smalltalk"
        else:
            intent = "question"
        return {**state, "intent": intent}

    def route_after_topic(state):
        return {"question": "retrieve", "smalltalk": "smalltalk", "off_topic": "off_topic"}[state["intent"]]

    def off_topic(state):
        return {**state, "answer": "Это не совсем по моей части — я помогаю с вопросами по IqDialer. Если есть что-то по системе, с радостью подскажу!",
                "needs_operator": False}

    def smalltalk(state):
        history_text = ""
        for msg in state.get("history", []):
            role = "Клиент" if msg.type == "human" else "Оператор"
            history_text += f"{role}: {msg.content}\n"
        prompt = f"""{system_prompt}

История диалога:
{history_text if history_text else "(это первое сообщение)"}

Вопрос клиента: {state['question']}
Ответ:"""
        answer = llm.invoke(prompt).content
        return {**state, "answer": answer, "needs_operator": False}

    def retrieve(state):
        q_lower = state["question"].lower()
        if re.search(r"верси|changelog|что нового|последн\w*\s*(измен|релиз|обновлен)", q_lower):
            latest = get_latest_changelog_source()
            if latest:
                chunks = get_document_chunks(latest)
                return {**state, "context": chunks[:8], "sources": [latest], "confidence": 0.99}

        store = get_store()
        results = store.similarity_search_with_score(state["question"], k=k)

        if results and results[0][1] > 0.6:
            results = results[:2]

        context = [d.page_content for d, s in results]
        top_sources = []
        if results:
            src = results[0][0].metadata.get("source", "")
            if src:
                top_sources.append(src)
        confidence = max([s for _, s in results], default=0.0)
        return {**state, "context": context, "sources": top_sources, "confidence": confidence}

    def generate_answer(state):
        needs_operator = state["confidence"] <= confidence_threshold

        if not needs_operator:
            context_text = "ГЛАВНЫЙ РЕЛЕВАНТНЫЙ ФРАГМЕНТ:\n" + state["context"][0]
            if len(state["context"]) > 1:
                context_text += "\n\nДОПОЛНИТЕЛЬНЫЙ КОНТЕКСТ (используй только если нужно):\n" + "\n\n".join(state["context"][1:])
        else:
            context_text = "(релевантная информация не найдена)"

        history_text = ""
        for msg in state.get("history", []):
            role = "Клиент" if msg.type == "human" else "Оператор"
            history_text += f"{role}: {msg.content}\n"

        prompt = f"""{system_prompt}

{context_text}

История диалога:
{history_text if history_text else "(это первое сообщение)"}

Вопрос клиента: {state['question']}
Ответ:"""

        answer = llm.invoke(prompt).content

        if not needs_operator and state.get("sources"):
            urls = [filename_to_url(s) for s in state["sources"]]
            urls = [u for u in urls if u]
            if urls:
                links = "\n".join(urls)
                answer += f"\n\nПодробнее:\n{links}"

        return {**state, "answer": answer, "needs_operator": needs_operator}

    graph = StateGraph(State)
    graph.add_node("validate", validate_input)
    graph.add_node("classify_topic", classify_topic)
    graph.add_node("retrieve", retrieve)
    graph.add_node("generate", generate_answer)
    graph.add_node("end_invalid", end_invalid)
    graph.add_node("off_topic", off_topic)
    graph.add_node("smalltalk", smalltalk)

    graph.set_entry_point("validate")
    graph.add_conditional_edges("validate", route_after_validate, {"classify_topic": "classify_topic", "end_invalid": "end_invalid"})
    graph.add_conditional_edges("classify_topic", route_after_topic, {"retrieve": "retrieve", "smalltalk": "smalltalk", "off_topic": "off_topic"})
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", END)
    graph.add_edge("end_invalid", END)
    graph.add_edge("off_topic", END)
    graph.add_edge("smalltalk", END)

    conn = sqlite3.connect("chat_history.db", check_same_thread=False)
    checkpointer = SqliteSaver(conn)
    return graph.compile(checkpointer=checkpointer)

def generate_title(question: str, answer: str, temperature: float = 0.1) -> str:
    from langchain_ollama import ChatOllama
    llm = ChatOllama(model="qwen2.5:14b", temperature=temperature)
    prompt = f"""Сформулируй короткий заголовок диалога (3-6 слов) на основе первого вопроса клиента службы поддержки IqDialer. Заголовок должен отражать суть вопроса. Без кавычек, без точки в конце.

Вопрос клиента: {question}

Заголовок:"""
    title = llm.invoke(prompt).content.strip().strip('"').strip("«»")
    if len(title) > 45:
        title = title[:45] + "…"
    return title