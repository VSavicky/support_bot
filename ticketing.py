import sqlite3
import uuid
from datetime import datetime
from abc import ABC, abstractmethod

DB_FILE = "tickets.db"


def _conn():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tickets (
            id TEXT PRIMARY KEY,
            summary TEXT,
            description TEXT,
            client_contact TEXT,
            thread_id TEXT,
            status TEXT,
            created_at TEXT,
            external_id TEXT,
            external_url TEXT
        )
    """)
    return conn


class TicketingBackend(ABC):
    @abstractmethod
    def create_ticket(self, summary: str, description: str, client_contact: str = None, thread_id: str = None) -> dict:
        ...

    @abstractmethod
    def list_tickets(self) -> list:
        ...

    @abstractmethod
    def update_status(self, ticket_id: str, status: str):
        ...


class LocalTicketingBackend(TicketingBackend):

    def create_ticket(self, summary, description, client_contact=None, thread_id=None) -> dict:
        ticket_id = str(uuid.uuid4())[:8]
        now = datetime.now().isoformat()
        conn = _conn()
        conn.execute(
            "INSERT INTO tickets (id, summary, description, client_contact, thread_id, status, created_at, external_id, external_url) "
            "VALUES (?, ?, ?, ?, ?, 'new', ?, NULL, NULL)",
            (ticket_id, summary, description, client_contact, thread_id, now),
        )
        conn.commit()
        conn.close()
        return {"id": ticket_id, "status": "new", "url": None}

    def list_tickets(self) -> list:
        conn = _conn()
        rows = conn.execute(
            "SELECT id, summary, description, client_contact, thread_id, status, created_at FROM tickets ORDER BY created_at DESC"
        ).fetchall()
        conn.close()
        return [
            {"id": r[0], "summary": r[1], "description": r[2], "client_contact": r[3],
             "thread_id": r[4], "status": r[5], "created_at": r[6]}
            for r in rows
        ]

    def update_status(self, ticket_id: str, status: str):
        conn = _conn()
        conn.execute("UPDATE tickets SET status = ? WHERE id = ?", (status, ticket_id))
        conn.commit()
        conn.close()


class OkdeskTicketingBackend(TicketingBackend):
 

    def __init__(self, base_url: str, api_token: str):
        self.base_url = base_url
        self.api_token = api_token

    def create_ticket(self, summary, description, client_contact=None, thread_id=None) -> dict:
        import requests
        resp = requests.post(
            f"{self.base_url}/api/v1/issues",
            params={"api_token": self.api_token},
            json={
                "issue": {
                    "title": summary,
                    "description": description,
                }
            },
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        return {"id": data.get("id"), "status": data.get("status", {}).get("code"), "url": f"{self.base_url}/issues/{data.get('id')}"}

    def list_tickets(self) -> list:
        raise NotImplementedError("Чтение заявок из Okdesk пока не реализовано")

    def update_status(self, ticket_id: str, status: str):
        raise NotImplementedError("Обновление статуса в Okdesk пока не реализовано")

# Пока пусто - используется локальное хранение.

OKDESK_API_TOKEN = ""
OKDESK_BASE_URL = "https://api.okdesk.ru"

if OKDESK_API_TOKEN:
    _backend = OkdeskTicketingBackend(OKDESK_BASE_URL, OKDESK_API_TOKEN)
else:
    _backend = LocalTicketingBackend()


def create_ticket(summary: str, description: str, client_contact: str = None, thread_id: str = None) -> dict:
    return _backend.create_ticket(summary, description, client_contact, thread_id)


def list_tickets() -> list:
    return _backend.list_tickets()


def update_status(ticket_id: str, status: str):
    return _backend.update_status(ticket_id, status)