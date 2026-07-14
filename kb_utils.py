import re
from langchain_ollama import OllamaEmbeddings
from langchain_qdrant import QdrantVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, FieldCondition, MatchValue, Filter

COLLECTION = "kb_docs"

embeddings = OllamaEmbeddings(model="bge-m3")


def get_client():
    return QdrantClient(url="http://localhost:6333")


def ensure_collection():
    client = get_client()
    if not client.collection_exists(COLLECTION):
        client.create_collection(
            collection_name=COLLECTION,
            vectors_config=VectorParams(size=1024, distance=Distance.COSINE),
        )
    return client


def get_store():
    client = ensure_collection()
    return QdrantVectorStore(client=client, collection_name=COLLECTION, embedding=embeddings)


def filename_to_url(filename: str) -> str | None:
    if filename.startswith("pdf__") or filename.startswith("internal__"):
        return None
    path = filename.replace(".md", "").replace(".txt", "").replace("__", "/")
    if path.endswith("/index"):
        path = path[: -len("index")]
    return f"https://demo.iqtek.ru/{path}"


def clean_navigation(text: str) -> str:
    lines = text.split("\n")
    cleaned = [l for l in lines if not re.match(r"^\s*\*\s*\[.*\]\(.*\.html.*\)\s*$", l)]
    return "\n".join(cleaned)


def clean_text(text: str) -> str:
    text = re.sub(r"\[?!\[.*?\]\(.*?\)\]?\(.*?\)", "", text)
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)
    return text


def split_qa(text):
    pattern = r"([*_\s]*Вопрос[*_\s]*:.*?)(?=[*_\s]*Вопрос[*_\s]*:|\Z)"
    matches = re.findall(pattern, text, re.DOTALL)
    return [m.strip() for m in matches if m.strip()]

def split_chat_dialogs(text: str, filename: str):
    """
    Разбивает txt-выгрузку переписок на отдельные диалоги.
    Диалоги в файле должны быть разделены пустой строкой (или несколькими).
    Внутри диалога ожидается построчный формат вида 'Клиент: ...' / 'Оператор: ...'.
    """
    blocks = re.split(r"\n\s*\n\s*\n+", text.strip())
    docs = []
    for block in blocks:
        block = block.strip()
        if len(block) < 10:
            continue
        if len(block) <= 1200:
            docs.append(Document(page_content=block, metadata={"source": filename}))
        else:
            for sub in _splitter.split_text(block):
                if sub.strip():
                    docs.append(Document(page_content=sub.strip(), metadata={"source": filename}))
    return docs

_splitter = RecursiveCharacterTextSplitter(chunk_size=700, chunk_overlap=100)



def split_preserving_code_blocks(text, filename):
    parts = re.split(r"(```.*?```)", text, flags=re.DOTALL)
    docs = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if part.startswith("```"):
            docs.append(Document(page_content=part, metadata={"source": filename}))
        else:
            for sub in _splitter.split_text(part):
                if sub.strip():
                    docs.append(Document(page_content=sub.strip(), metadata={"source": filename}))
    return docs


def chunk_document(text: str, filename: str):
    text = clean_navigation(text)
    text = clean_text(text)
    if "chat" in filename.lower() or "чат" in filename.lower():
        return split_chat_dialogs(text, filename)
    if "faq" in filename.lower():
        qa_chunks = split_qa(text)
        return [Document(page_content=c, metadata={"source": filename}) for c in qa_chunks]
    return split_preserving_code_blocks(text, filename)


def add_document(text: str, filename: str) -> int:
    """Добавляет документ в базу. Если документ с таким именем уже есть, то сначала удаляет старую версию."""
    delete_document(filename)
    chunks = chunk_document(text, filename)
    if chunks:
        store = get_store()
        store.add_documents(chunks)
    return len(chunks)


def delete_document(filename: str):
    client = ensure_collection()
    client.delete(
        collection_name=COLLECTION,
        points_selector=Filter(
            must=[FieldCondition(key="metadata.source", match=MatchValue(value=filename))]
        ),
    )


def list_documents():
    """Возвращает {filename: chunk_count} по всем документам в базе."""
    client = ensure_collection()
    counts = {}
    next_offset = None
    while True:
        points, next_offset = client.scroll(
            collection_name=COLLECTION,
            limit=500,
            offset=next_offset,
            with_payload=True,
            with_vectors=False,
        )
        for p in points:
            src = p.payload.get("metadata", {}).get("source", "неизвестно")
            counts[src] = counts.get(src, 0) + 1
        if next_offset is None:
            break
    return counts


def clear_all():
    client = get_client()
    if client.collection_exists(COLLECTION):
        client.delete_collection(COLLECTION)
    ensure_collection()

CATEGORY_NAMES = {
    "faq": "FAQ",
    "changelog": "Изменения в релизах",
    "integration": "Интеграция",
    "operator": "Панель оператора",
    "superviser": "Панель супервайзера",
    "chats": "Чаты с клиентами",
}


def categorize(filename: str) -> str:
    if "chat" in filename.lower() or "чат" in filename.lower():
        return CATEGORY_NAMES["chats"]
    if filename.startswith("pdf__") or filename.startswith("internal__"):
        return "Полная документация (PDF)"
    parts = filename.replace(".md", "").replace(".txt", "").split("__")
    if len(parts) >= 3:
        key = parts[2]
        return CATEGORY_NAMES.get(key, "Общее")
    return "Общее"

def get_latest_changelog_source():
    docs = list_documents()
    changelog_files = [f for f in docs if "changelog" in f.lower()]
    if not changelog_files:
        return None

    def version_tuple(fname):
        m = re.search(r"(\d+)_(\d+)_(\d+)", fname)
        return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)

    changelog_files.sort(key=version_tuple, reverse=True)
    return changelog_files[0]


def get_document_chunks(filename: str):
    client = ensure_collection()
    chunks = []
    next_offset = None
    while True:
        points, next_offset = client.scroll(
            collection_name=COLLECTION,
            limit=500,
            offset=next_offset,
            with_payload=True,
            with_vectors=False,
            scroll_filter=Filter(
                must=[FieldCondition(key="metadata.source", match=MatchValue(value=filename))]
            ),
        )
        for p in points:
            chunks.append(p.payload.get("page_content", ""))
        if next_offset is None:
            break
    return chunks