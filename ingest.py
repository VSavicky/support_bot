import os
from kb_utils import add_document, clear_all

folder = r"C:\Users\BOBA4\docs_for_ragflow"

clear_all()

for filename in os.listdir(folder):
    if filename.endswith(".md"):
        path = os.path.join(folder, filename)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        count = add_document(text, filename)
        print(f"Загружено: {filename} — {count} чанков")