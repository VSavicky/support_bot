import sqlite3
import threading
from datetime import datetime

DB_FILE = "chat_sessions.db"
_lock = threading.Lock()


def _conn():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            thread_id TEXT PRIMARY KEY,
            title TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pending (
            thread_id TEXT PRIMARY KEY,
            question TEXT,
            status TEXT,
            answer TEXT,
            needs_operator INTEGER,
            confidence REAL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS message_meta (
            thread_id TEXT,
            msg_index INTEGER,
            confidence REAL,
            needs_operator INTEGER,
            timestamp TEXT,
            duration_seconds REAL,
            PRIMARY KEY (thread_id, msg_index)
        )
    """)
    try:
        conn.execute("ALTER TABLE message_meta ADD COLUMN duration_seconds REAL")
    except sqlite3.OperationalError:
        pass
    return conn


def create_session(thread_id: str):
    now = datetime.now().isoformat()
    conn = _conn()
    conn.execute(
        "INSERT OR IGNORE INTO sessions (thread_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (thread_id, "Новый диалог", now, now),
    )
    conn.commit()
    conn.close()


def touch_session(thread_id: str, title: str = None):
    now = datetime.now().isoformat()
    conn = _conn()
    if title:
        conn.execute("UPDATE sessions SET title = ?, updated_at = ? WHERE thread_id = ?", (title, now, thread_id))
    else:
        conn.execute("UPDATE sessions SET updated_at = ? WHERE thread_id = ?", (now, thread_id))
    conn.commit()
    conn.close()


def rename_session(thread_id: str, new_title: str):
    conn = _conn()
    conn.execute("UPDATE sessions SET title = ? WHERE thread_id = ?", (new_title.strip() or "Новый диалог", thread_id))
    conn.commit()
    conn.close()


def list_sessions():
    conn = _conn()
    rows = conn.execute(
        "SELECT thread_id, title, created_at, updated_at FROM sessions ORDER BY updated_at DESC"
    ).fetchall()
    conn.close()
    return [{"thread_id": r[0], "title": r[1], "created_at": r[2], "updated_at": r[3]} for r in rows]


def delete_session(thread_id: str):
    conn = _conn()
    conn.execute("DELETE FROM sessions WHERE thread_id = ?", (thread_id,))
    conn.execute("DELETE FROM pending WHERE thread_id = ?", (thread_id,))
    conn.execute("DELETE FROM message_meta WHERE thread_id = ?", (thread_id,))
    conn.commit()
    conn.close()


def count_sessions():
    conn = _conn()
    n = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    conn.close()
    return n


def get_pending(thread_id: str):
    conn = _conn()
    row = conn.execute(
        "SELECT question, status, answer, needs_operator, confidence FROM pending WHERE thread_id = ?",
        (thread_id,),
    ).fetchone()
    conn.close()
    if not row:
        return None
    return {
        "question": row[0], "status": row[1], "answer": row[2],
        "needs_operator": bool(row[3]) if row[3] is not None else False,
        "confidence": row[4],
    }


def clear_pending(thread_id: str):
    conn = _conn()
    conn.execute("DELETE FROM pending WHERE thread_id = ?", (thread_id,))
    conn.commit()
    conn.close()


def save_message_meta(thread_id: str, msg_index: int, confidence, needs_operator, duration_seconds):
    now = datetime.now().isoformat()
    conn = _conn()
    conn.execute(
        "INSERT OR REPLACE INTO message_meta (thread_id, msg_index, confidence, needs_operator, timestamp, duration_seconds) VALUES (?, ?, ?, ?, ?, ?)",
        (thread_id, msg_index, confidence, int(bool(needs_operator)), now, duration_seconds),
    )
    conn.commit()
    conn.close()


def get_message_meta(thread_id: str):
    conn = _conn()
    rows = conn.execute(
        "SELECT msg_index, confidence, needs_operator, timestamp, duration_seconds FROM message_meta WHERE thread_id = ?",
        (thread_id,),
    ).fetchall()
    conn.close()
    return {r[0]: {"confidence": r[1], "needs_operator": bool(r[2]), "timestamp": r[3], "duration_seconds": r[4]} for r in rows}


def start_generation(thread_id: str, question: str, app, is_first_message: bool):
    existing = get_pending(thread_id)
    if existing and existing["status"] == "generating":
        return

    with _lock:
        conn = _conn()
        conn.execute(
            "INSERT OR REPLACE INTO pending (thread_id, question, status, answer, needs_operator, confidence) "
            "VALUES (?, ?, 'generating', NULL, NULL, NULL)",
            (thread_id, question),
        )
        conn.commit()
        conn.close()

    thread = threading.Thread(
        target=_run_generation,
        args=(thread_id, question, app, is_first_message),
        daemon=True,
    )
    thread.start()


def _run_generation(thread_id: str, question: str, app, is_first_message: bool):
    import time
    from langchain_core.messages import HumanMessage, AIMessage
    from core import generate_title

    config = {"configurable": {"thread_id": thread_id}}
    try:
        start_time = time.time()
        result = app.invoke(
            {"question": question, "history": [HumanMessage(content=question)]},
            config=config,
        )
        duration = round(time.time() - start_time, 1)

        app.update_state(config, {"history": [AIMessage(content=result["answer"])]})

        new_state = app.get_state(config)
        new_history = new_state.values.get("history", [])
        assistant_index = len(new_history) - 1
        save_message_meta(thread_id, assistant_index, result.get("confidence"), result.get("needs_operator"), duration)

        if is_first_message:
            title = generate_title(question, result["answer"])
            touch_session(thread_id, title=title)
        else:
            touch_session(thread_id)

        conn = _conn()
        conn.execute(
            "UPDATE pending SET status = 'done', answer = ?, needs_operator = ?, confidence = ? WHERE thread_id = ?",
            (result["answer"], int(bool(result.get("needs_operator"))), result.get("confidence"), thread_id),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        conn = _conn()
        conn.execute(
            "UPDATE pending SET status = 'error', answer = ? WHERE thread_id = ?",
            (f"Произошла ошибка: {e}", thread_id),
        )
        conn.commit()
        conn.close()