import json
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from core import build_graph
from chat_store import create_session, start_generation, get_pending, clear_pending

SETTINGS_FILE = "settings.json"


def load_settings():
    default = {"k": 6, "confidence_threshold": 0.25, "temperature": 0.15}
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        default.update(saved)
    return default


settings = load_settings()
app_graph = build_graph(settings["k"], settings["confidence_threshold"], settings["temperature"])

app = FastAPI(title="IqDialer Support Bot API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    confidence: float | None = None
    needs_operator: bool = False


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    session_id = req.session_id or f"ext_{os.urandom(4).hex()}"
    create_session(session_id)

    from langchain_core.messages import HumanMessage, AIMessage
    config = {"configurable": {"thread_id": session_id}}

    state = app_graph.get_state(config)
    history = state.values.get("history", []) if state.values else []
    is_first = len(history) == 0

    result = app_graph.invoke(
        {"question": req.message, "history": [HumanMessage(content=req.message)]},
        config=config,
    )
    app_graph.update_state(config, {"history": [AIMessage(content=result["answer"])]})

    return ChatResponse(
        session_id=session_id,
        answer=result["answer"],
        confidence=result.get("confidence"),
        needs_operator=result.get("needs_operator", False),
    )


@app.get("/health")
def health():
    return {"status": "ok"}